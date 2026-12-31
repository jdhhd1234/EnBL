"""Enfusion 프리팹(.et)을 부품, 텍스처, 골격과 함께 .blend로 바꾼다."""

import json
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

from enbl import EnblError, assets, blender, workbench_job
from enbl.anim_import import load_clips
from enbl.region_import import RegionBuilder, game_folders, inner_path


def shown_parts(records):
    """보이는 부품과 그 부모만 남기고 번호를 다시 매긴다."""
    needed = set()
    for i, record in enumerate(records):
        if not record["model"]:
            continue
        chain = []
        while i >= 0 and i not in chain:
            chain.append(i)
            i = records[i]["parent"]
        # 주머니 속 물건에 붙은 부품도 보이지 않는다.
        if all(records[j]["visible"] for j in chain):
            needed.update(chain)
    order = sorted(needed)
    numbers = {old: new for new, old in enumerate(order)}
    parts = []
    for i in order:
        record = records[i]
        name = PurePosixPath(record["prefab"] or record["model"]).stem
        # Hierarchy가 없는 가구는 부모가 없다. 첫 부품이 프리팹 자신이다.
        parent = numbers.get(record["parent"], 0)
        parts.append({**record, "name": name or record["class"],
                      "parent": parent if numbers[i] else -1})
    return parts


def import_prefab(name, output, force=False, clips=(), texture_size=2048,
                  report=print):
    """프리팹을 .blend로 저장하고 결과 정보를 돌려준다."""
    output = Path(output).resolve()
    if output.suffix.lower() != ".blend":
        raise EnblError("출력 파일은 .blend여야 합니다.")
    source = Path(name).resolve()
    index = assets.AssetIndex(source.parent if source.is_file() else None)
    asset = index.find(
        source.as_posix() if source.is_file() else name, ".et")

    with blender.safe_output(output, force) as temporary, \
            tempfile.TemporaryDirectory(prefix="enbl-") as folder:
        folder = Path(folder)
        warnings = []
        animations = load_clips(index, clips, folder, warnings)

        report("1/3 Workbench에서 프리팹 읽는 중...")
        records = [r for r in workbench_job.export_prefab(
            inner_path(asset), game_folders(index)) if r["type"] == "part"]
        parts = shown_parts(records)
        if not parts:
            raise EnblError(f"보이는 모델이 없는 프리팹입니다: {asset['path']}")

        report("2/3 모델과 텍스처 변환 중...")
        textures = folder / "textures"
        textures.mkdir()
        builder = RegionBuilder(
            index, asset, folder, textures, texture_size)
        with builder.pool:
            packages = builder.read_models({p["model"] for p in parts})
            materials = builder.read_materials(
                builder.find_materials(packages, parts))
        manifest = folder / "manifest.json"
        manifest.write_text(json.dumps({
            "name": PurePosixPath(asset["path"]).stem,
            "source": asset["path"], "parts": parts, "packages": packages,
            "materials": materials, "clips": animations,
        }), encoding="utf-8")

        report("3/3 Blender에서 조립 중...")
        info = blender.build_prefab(manifest, temporary)
    info["warnings"] = sorted(
        set(warnings + builder.warnings)) + info["warnings"]
    info["skipped"] = Counter(
        r["class"] for r in records if r["visible"] and not r["model"])
    return info
