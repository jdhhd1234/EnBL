"""Enfusion .xob를 머티리얼, 텍스처와 함께 .blend로 바꾼다."""

import json
import re
import tempfile
from pathlib import Path, PurePosixPath

from enbl import EnblError, assets, blender, core

TEXTURE_REFERENCE = re.compile(r"\{[0-9A-Fa-f]{16}\}.*\.edds", re.IGNORECASE)
MAX_INHERITANCE = 32


def load_material(index, reference, origin, warnings):
    """부모 .emat의 값까지 합친 머티리얼을 읽는다."""
    material = {"class": "", "properties": {}}
    for _ in range(MAX_INHERITANCE):
        asset = index.resolve(reference, origin)
        if asset is None:
            warnings.append(f"머티리얼을 찾을 수 없음: {reference}")
            return material
        origin = asset["path"]
        nodes = core.parse_text(assets.read(asset), origin)
        if not nodes:
            warnings.append(f"빈 머티리얼: {origin}")
            return material
        root = nodes[0]
        material["class"] = material["class"] or root["type"]
        for node in root.get("children", []):
            # 자식의 값이 부모보다 우선한다. 텍스처는 자기 파일 기준으로 찾는다.
            material["properties"].setdefault(
                node["type"], {"values": node["values"], "origin": origin})
        reference = root["parent"]
        if not reference:
            return material
    warnings.append(f"머티리얼 상속이 너무 깊음: {origin}")
    return material


def _extract_texture(index, reference, origin, folder, done, warnings):
    asset = index.resolve(reference, origin)
    if asset is None:
        warnings.append(f"텍스처를 찾을 수 없음: {reference}")
        return None
    if asset["path"] not in done:
        # 다른 폴더에 같은 이름의 텍스처가 있어도 섞이지 않게 번호를 붙인다.
        target = folder / str(len(done))
        target.mkdir()
        target /= PurePosixPath(asset["path"]).stem + ".dds"
        try:
            target.write_bytes(core.edds_to_dds(assets.read(asset)))
        except EnblError as error:
            warnings.append(f"텍스처를 읽을 수 없음: {asset['path']}: {error}")
            return None
        done[asset["path"]] = str(target)
    return done[asset["path"]]


def _prepare_materials(index, model, origin, folder, warnings):
    done = {}
    materials = []
    for entry in model["materials"]:
        material = load_material(index, entry["path"], origin, warnings)
        textures = []
        values = {}
        for slot, item in material["properties"].items():
            first = item["values"][0] if item["values"] else ""
            if TEXTURE_REFERENCE.fullmatch(first):
                file = _extract_texture(
                    index, first, item["origin"], folder, done, warnings)
                if file:
                    textures.append({"slot": slot, "file": file})
            else:
                values[slot] = item["values"]
        materials.append({**entry, "class": material["class"],
                          "values": values, "textures": textures})
    return materials


def import_xob(name, output, force=False):
    """모델을 .blend로 저장하고 결과 정보를 돌려준다."""
    output = Path(output).resolve()
    if output.suffix.lower() != ".blend":
        raise EnblError("출력 파일은 .blend여야 합니다.")

    source = Path(name).resolve()
    if source.is_file():
        index = assets.AssetIndex(source.parent)
        name = source.as_posix()
    else:
        index = assets.AssetIndex()
    asset = index.find(name, ".xob")

    warnings = []
    with blender.safe_output(output, force) as temporary, \
            tempfile.TemporaryDirectory(prefix="enbl-") as folder:
        folder = Path(folder)
        package = core.read_xob(assets.read(asset), asset["path"])
        header, _, _ = package.partition(b"\n")
        materials = _prepare_materials(
            index, json.loads(header), asset["path"], folder, warnings)
        (folder / "model.bin").write_bytes(package)
        manifest = folder / "manifest.json"
        manifest.write_text(json.dumps({
            "name": PurePosixPath(asset["path"]).stem,
            "source": asset["path"],
            "model": str(folder / "model.bin"),
            "materials": materials,
        }), encoding="utf-8")
        info = blender.build_scene(manifest, temporary)
    info["warnings"] = list(dict.fromkeys(warnings + info["warnings"]))
    return info
