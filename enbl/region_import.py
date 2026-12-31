"""Enfusion 맵의 구역을 지형, 에셋, 텍스처와 함께 .blend로 바꾼다."""

import json
import os
import tempfile
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from enbl import EnblError, assets, blender, core, workbench_job
from enbl.xob_import import load_material, split_material

MAX_SIZE = 2000
WORLD_NAMES = {"everon": "worlds/Eden/Eden.ent"}


def find_world(index, name):
    path = WORLD_NAMES.get(name.lower(), name)
    if not path.lower().endswith(".ent"):
        path += ".ent"
    if Path(path).is_file():
        path = Path(path).resolve().as_posix()
    return index.find(path, ".ent")


def used_materials(package):
    """가장 자세한 LOD가 실제로 쓰는 머티리얼 번호를 돌려준다."""
    header, _, data = package.partition(b"\n")
    lod = json.loads(header)["lods"][0]
    # 순서: 삼각형마다 정점 번호 3개(u32), 그다음 머티리얼 번호(u32).
    start = lod["triangles"] * 12
    end = start + lod["triangles"] * 4
    return set(memoryview(data)[start:end].cast("I"))


def inner_path(asset):
    if "pak" in asset:
        return asset["path"][len(asset["pak"]) + 1:]
    return asset["path"]


def game_folders(index):
    """Workbench가 애드온을 찾을 폴더. 게임 폴더가 먼저 온다."""
    game = [Path(a["pak"]).parent.parent for a in index.assets
            if "pak" in a and a["path"].lower().endswith(".terr")]
    return list(dict.fromkeys(game + index.addon_folders()))


class RegionBuilder:
    """Workbench가 읽은 구역에 필요한 에셋을 모아 manifest를 만든다."""

    def __init__(self, index, world, folder, textures, texture_size):
        self.index = index
        self.world = world["path"]
        self.folder = folder
        self.textures = textures
        self.texture_size = texture_size
        self.warnings = []
        self.pool = ThreadPoolExecutor(min(8, os.cpu_count() or 1))

    def build(self, records, center, size):
        groups = {}
        for record in records:
            groups.setdefault(record["type"], []).append(record)
        models = groups.get("model", [])
        roads = groups.get("road", [])
        cables = groups.get("cables", [])
        lakes = groups.get("lake", [])

        packages = self.read_models({m["model"] for m in models})
        surfaces = groups["surfaces"][0]["materials"]
        terrain = self.read_terrain(
            groups["terrain"][0], groups["heights"], surfaces)
        others = [item["material"] for item in roads + cables + lakes]
        others += [surfaces[i] for i in terrain["surfaces"]]
        wanted = self.find_materials(packages, models, others)

        return {
            "name": PurePosixPath(self.world).stem,
            "source": self.world, "center": center, "size": size,
            "packages": packages, "materials": self.read_materials(wanted),
            "models": [m for m in models if m["model"] in packages],
            "roads": roads, "cables": cables, "lakes": lakes,
            "terrain": {**terrain, "materials": surfaces},
        }

    def find_materials(self, packages, models, others=()):
        """필요한 머티리얼마다 참조를 찾을 기준이 되는 에셋을 돌려준다."""
        wanted = {}
        for package in packages.values():
            for i in package["used"]:
                wanted.setdefault(
                    package["materials"][i]["path"], package["path"])
        changed = [
            model["materials"][package["materials"][i]["name"]]
            for model in models if (package := packages.get(model["model"]))
            for i in package["used"]
            if package["materials"][i]["name"] in model["materials"]]
        for reference in [*changed, *others]:
            wanted.setdefault(reference, self.world)
        wanted.pop("", None)
        return wanted

    def read_models(self, references):
        def read(item):
            number, reference = item
            asset = self.index.resolve(reference, self.world)
            if asset is None:
                self.warnings.append(f"모델을 찾을 수 없음: {reference}")
                return None
            try:
                package = core.read_xob(assets.read(asset), asset["path"])
            except EnblError as error:
                self.warnings.append(f"모델을 읽을 수 없음: {error}")
                return None
            path = self.folder / f"model{number}.bin"
            path.write_bytes(package)
            header = json.loads(package.partition(b"\n")[0])
            return reference, {
                "file": str(path), "path": asset["path"],
                "name": PurePosixPath(asset["path"]).stem,
                "materials": header["materials"],
                "used": sorted(used_materials(package))}

        found = self.pool.map(read, enumerate(sorted(references - {""})))
        return dict(item for item in found if item)

    def read_materials(self, wanted):
        """모든 머티리얼을 읽고, 겹치는 텍스처는 한 번만 변환한다."""
        def read(item):
            reference, origin = item
            material = load_material(
                self.index, reference, origin, self.warnings)
            return reference, material["class"], *split_material(material)

        found = list(self.pool.map(read, wanted.items()))
        files = {}
        for _, _, references, _ in found:
            for _, reference, origin in references:
                asset = self.index.resolve(reference, origin)
                if asset is None:
                    self.warnings.append(f"텍스처를 찾을 수 없음: {reference}")
                else:
                    files[reference, origin] = asset
        unique = {asset["path"]: asset for asset in files.values()}
        paths = dict(zip(unique, self.pool.map(
            self.extract_texture, unique.values())))

        materials = {}
        for reference, kind, references, values in found:
            textures = []
            for slot, texture, origin in references:
                asset = files.get((texture, origin))
                if asset and paths[asset["path"]]:
                    textures.append(
                        {"slot": slot, "file": paths[asset["path"]]})
            path = reference.rpartition("}")[2]
            materials[reference] = {
                "name": PurePosixPath(path).stem, "path": reference,
                "class": kind, "values": values, "textures": textures}
        return materials

    def extract_texture(self, asset):
        # 이름이 같은 텍스처가 섞이지 않게 경로마다 다른 폴더에 둔다.
        name = f"{zlib.crc32(inner_path(asset).lower().encode()):08x}"
        target = self.textures / name / (
            PurePosixPath(asset["path"]).stem + ".dds")
        try:
            content = core.edds_to_dds(assets.read(asset), self.texture_size)
        except EnblError as error:
            self.warnings.append(
                f"텍스처를 읽을 수 없음: {asset['path']}: {error}")
            return None
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(content)
        return str(target)

    def find_terrain(self, surfaces):
        """맵과 표면 재질이 같은 .terr를 찾는다. 여럿이면 맵과 가까운 것이다."""
        found = []
        for asset in self.index.assets:
            if not asset["path"].lower().endswith(".terr"):
                continue
            try:
                info = core.read_terrain(assets.read(asset), asset["path"])
            except EnblError:
                continue
            if info["materials"] == surfaces:
                found.append((asset, info))
        if not found:
            return None
        return max(found, key=lambda item: assets.closeness(
            item[0]["path"], self.world))

    def read_terrain(self, record, rows, surfaces):
        terrain = {
            "cell": record["cell"], "min": record["min"],
            "start": record["start"], "count": record["count"],
            "ocean": record["ocean"], "tiles": [], "surfaces": [],
            "heights": [row["values"] for row in rows]}
        found = self.find_terrain(surfaces)
        if not found:
            self.warnings.append("지형 재질 파일(.terr)을 찾을 수 없음")
            return terrain
        asset, info = found
        path = PurePosixPath(asset["path"])
        prefix = f"{path.parent}/.Data/{path.stem}_".lower()
        by_path = {a["path"].lower(): a for a in self.index.assets
                   if a["path"].lower().startswith(prefix)}

        cells = info["tile_cells"]
        terrain["tile_cells"] = cells
        columns = -(-info["cells"][0] // cells)
        used = set()
        for tile_z in self.tile_range(record, 1, cells):
            for tile_x in self.tile_range(record, 0, cells):
                stem = f"{prefix}{tile_z * columns + tile_x}"
                tile = by_path.get(stem + ".ttile")
                color = by_path.get(stem + "_supertexture.edds")
                if tile is None:
                    self.warnings.append(f"지형 조각을 찾을 수 없음: {stem}")
                    continue
                content = core.read_terrain_tile(
                    assets.read(tile), tile["path"])
                file = self.folder / f"tile{len(terrain['tiles'])}.bin"
                file.write_bytes(content)
                used.update(memoryview(content)[4:].cast("H"))
                terrain["tiles"].append({
                    "x": tile_x, "z": tile_z, "materials": str(file),
                    "color": color and self.extract_texture(color)})
        terrain["surfaces"] = sorted(used)
        return terrain

    @staticmethod
    def tile_range(record, axis, cells):
        first = record["start"][axis]
        last = first + record["count"][axis] - 2
        return range(first // cells, last // cells + 1)


def import_region(name, center, size, output, force=False, texture_size=1024,
                  report=print):
    """구역을 .blend로 저장하고 결과 정보를 돌려준다."""
    output = Path(output).resolve()
    if output.suffix.lower() != ".blend":
        raise EnblError("출력 파일은 .blend여야 합니다.")
    if not 0 < size <= MAX_SIZE:
        raise EnblError(f"구역 크기는 0보다 크고 {MAX_SIZE}m 이하여야 합니다.")
    if texture_size < 1:
        raise EnblError("텍스처 크기는 1 이상이어야 합니다.")

    index = assets.AssetIndex()
    world = find_world(index, name)
    with blender.safe_output(output, force) as temporary, \
            tempfile.TemporaryDirectory(prefix="enbl-") as folder:
        report("1/3 Workbench에서 구역 읽는 중...")
        records = workbench_job.export_region(
            inner_path(world), game_folders(index), center, size)

        report("2/3 모델과 텍스처 변환 중...")
        textures = output.with_name(output.stem + "_textures")
        textures.mkdir(exist_ok=True)
        builder = RegionBuilder(
            index, world, Path(folder), textures, texture_size)
        with builder.pool:
            manifest = builder.build(records, center, size)
        manifest_path = Path(folder) / "manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        report("3/3 Blender에서 조립 중...")
        info = blender.build_region(manifest_path, temporary)
    info["warnings"] = sorted(set(builder.warnings)) + info["warnings"]
    info["skipped"] = Counter(
        r["class"] for r in records if r["type"] == "skipped")
    info["textures"] = str(textures)
    return info
