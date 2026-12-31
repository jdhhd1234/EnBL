"""Enfusion .xob를 머티리얼, 텍스처와 함께 .blend로 바꾼다."""

import json
import re
import tempfile
from pathlib import Path, PurePosixPath

from enbl import EnblError, assets, blender, core
from enbl.anim_import import load_clips

TEXTURE_REFERENCE = re.compile(r"\{[0-9A-Fa-f]{16}\}.*\.edds", re.IGNORECASE)
MAX_INHERITANCE = 32


def _parse_material(content, name):
    try:
        return core.parse_text(content, name)
    except EnblError:
        # 게임에도 마지막 괄호가 빠진 .emat이 있고, 엔진은 그대로 읽는다.
        return core.parse_text(content + b"\n}", name)


def load_material(index, reference, origin, warnings):
    """부모 .emat의 값까지 합친 머티리얼을 읽는다."""
    material = {"class": "", "properties": {}}
    for _ in range(MAX_INHERITANCE):
        asset = index.resolve(reference, origin)
        if asset is None:
            warnings.append(f"머티리얼을 찾을 수 없음: {reference}")
            return material
        origin = asset["path"]
        try:
            nodes = _parse_material(assets.read(asset), origin)
        except EnblError as error:
            warnings.append(f"머티리얼을 읽을 수 없음: {error}")
            return material
        if not nodes:
            warnings.append(f"빈 머티리얼: {origin}")
            return material
        root = nodes[0]
        material["class"] = material["class"] or root["type"]
        for node in root.get("children", []):
            # 자식의 값이 부모보다 우선한다. 텍스처는 자기 파일 기준으로 찾는다.
            material["properties"].setdefault(
                node["type"], {"values": node["values"], "origin": origin,
                               "children": node.get("children", [])})
        reference = root["parent"]
        if not reference:
            return material
    warnings.append(f"머티리얼 상속이 너무 깊음: {origin}")
    return material


def split_material(material):
    """머티리얼을 텍스처 참조 목록과 나머지 값으로 나눈다."""
    textures = []
    values = {}
    for slot, item in material["properties"].items():
        first = item["values"][0] if item["values"] else ""
        if TEXTURE_REFERENCE.fullmatch(first):
            textures.append((slot, first, item["origin"]))
        else:
            values[slot] = item["values"]
    for slot, item in material["properties"].items():
        if item["values"][:1] == ["MatUVTransform"]:
            fields = {node["type"]: float(node["values"][0])
                      for node in item["children"]}
            values[slot] = [
                fields.get("TilingU", 1.0), fields.get("TilingV", 1.0),
                fields.get("OffsetU", 0.0), fields.get("OffsetV", 0.0),
                fields.get("Rotation", 0.0)]
    return textures, values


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
        references, values = split_material(material)
        for slot, reference, material_path in references:
            file = _extract_texture(
                index, reference, material_path, folder, done, warnings)
            if file:
                textures.append({"slot": slot, "file": file})
        materials.append({**entry, "class": material["class"],
                          "values": values, "textures": textures})
    return materials


def import_xob(name, output, force=False, clips=()):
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
            "clips": load_clips(index, clips, folder, warnings),
        }), encoding="utf-8")
        info = blender.build_scene(manifest, temporary)
    info["warnings"] = list(dict.fromkeys(warnings + info["warnings"]))
    return info
