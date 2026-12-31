import json
import struct
import subprocess
from pathlib import Path

import pytest

from enbl import EnblError, blender, core, region_import, workbench_job
from enbl.xob_import import split_material

DATA = Path(__file__).parent / "data"
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1]


def test_terrain_files():
    """Workbench에서 만든 지형. 설정값은 README의 출처에 적혀 있다."""
    info = core.read_terrain((DATA / "probe.terr").read_bytes(), "probe.terr")
    assert info == {
        "tile_cells": 64, "cells": [256, 128], "cell_size": 1.5,
        "materials": ["{E755137CEA663544}system/terrain/default.emat"]}
    content = (DATA / "probe_7.ttile").read_bytes()
    tile = core.read_terrain_tile(content, "probe_7.ttile")
    side = int.from_bytes(tile[:4], "little")
    assert side == 128 and tile[4:] == bytes(side * side * 2)


@pytest.mark.parametrize("read, name", [
    (core.read_terrain, "probe.terr"),
    (core.read_terrain_tile, "probe_7.ttile"),
])
def test_damaged_terrain_is_rejected(read, name):
    content = (DATA / name).read_bytes()
    for size in (0, 4, 11, 40, len(content) // 2):
        with pytest.raises(EnblError):
            read(content[:size], name)
    # 값이 깨져도 강제 종료되지 않고, 오류나 정상 결과로 끝나야 한다.
    for position in range(0, len(content), len(content) // 60 + 1):
        broken = bytearray(content)
        broken[position] ^= 0xFF
        try:
            read(bytes(broken), name)
        except EnblError as error:
            assert "종료 코드" not in str(error)


def test_uv_transform_is_kept(tmp_path):
    path = tmp_path / "a.emat"
    path.write_text('MatPBRMulti {\n Color_1 1 0 0 1\n UVTransform_1 '
                    'MatUVTransform "{00000000000000A1}" {\n  TilingU 2\n'
                    '  OffsetV 0.25\n  Rotation 90\n }\n}')
    root = core.parse(path)[0]
    textures, values = split_material({"properties": {
        node["type"]: {**node, "origin": ""} for node in root["children"]}})
    assert textures == []
    assert values["UVTransform_1"] == [2, 1, 0, 0.25, 90]
    assert values["Color_1"] == ["1", "0", "0", "1"]


def test_unfinished_workbench_result(tmp_path):
    path = tmp_path / "enbl_region.jsonl"
    with pytest.raises(EnblError, match="끝까지"):
        workbench_job._read_result(path)
    path.write_text('{"type":"terrain"}\n{"type":"hei')
    with pytest.raises(EnblError, match="끝까지"):
        workbench_job._read_result(path)
    path.write_text('{"type":"error","message":"no world"}\n')
    with pytest.raises(EnblError, match="no world"):
        workbench_job._read_result(path)


def test_mod_world_uses_its_own_addon(tmp_path):
    world = tmp_path / "모드/Worlds/My.ent"
    world.parent.mkdir(parents=True)
    world.touch()
    assert workbench_job._find_project(world) is None
    project = tmp_path / "모드/addon.gproj"
    project.write_text('GameProject {\n ID "My"\n GUID "00000000000000A1"\n}')
    assert workbench_job._find_project(world) == (
        project.parent, "00000000000000A1")

    workbench_job._prepare_addon(
        tmp_path / "work", workbench_job._find_project(world))
    copy = core.parse(tmp_path / "work/addon.gproj")[0]["children"]
    dependencies = next(n for n in copy if n["type"] == "Dependencies")
    assert "00000000000000A1" in json.dumps(dependencies)
    assert "00000000000000A1" not in (
        workbench_job.ADDON / "addon.gproj").read_text()


CHECK_SCENE = """
import bpy, json
from mathutils import Vector
terrain = bpy.data.objects["Terrain"]
road = next(iter(bpy.data.collections["Roads"].objects))
gaps = []
for v in road.data.vertices:
    hit = terrain.ray_cast(Vector((v.co.x, v.co.y, 999)), Vector((0, 0, -1)))
    if hit[0]:
        gaps.append(v.co.z - hit[1].z)
props = [o for o in bpy.data.objects if o.name.startswith("box2mat")]
water = bpy.data.objects["Ocean"].data
ground = props[1].material_slots
print("SCENE:" + json.dumps({
    "corners": [list(terrain.data.vertices[i].co) for i in (0, 4, 20, 24)],
    "gaps": [min(gaps), max(gaps)], "count": len(gaps),
    "up": min(p.normal.z for o in (terrain, road)
              for p in o.data.polygons),
    "shared": props[0].data == props[1].data,
    "matrices": [[[round(v, 5) for v in r] for r in o.matrix_world]
                 for o in props],
    "water": [water.vertices[0].co.z, water.polygons[0].normal.z],
    "ground": [s.material.name for s in ground if s.link == "OBJECT"],
    "center": list(bpy.context.scene["enfusion_center"]),
}))
"""


def test_region_in_blender(tmp_path):
    model = tmp_path / "model.bin"
    package = core.read_xob((DATA / "box2mat.xob").read_bytes(), "box2mat")
    model.write_bytes(package)
    slots = json.loads(package.partition(b"\n")[0])["materials"]
    used = sorted(region_import.used_materials(package))
    assert used == [0, 1] and len(slots) == 2
    tile = tmp_path / "tile.bin"
    tile.write_bytes(struct.pack("<I", 128) + bytes(128 * 128 * 2))

    def material(kind):
        return {"name": kind, "path": kind, "class": kind,
                "values": {}, "textures": []}

    # 90도 돌리고 x = 1, 높이 30, z = 2에 놓은 모델. 축은 x, y, z 순서다.
    turned = [0, 0, -1, 0, 1, 0, 1, 0, 0, 1, 30, 2]
    manifest = {
        "name": "Test", "source": "Test.ent", "center": [104, 44],
        "size": 8, "cables": [], "lakes": [],
        "materials": {
            "road": material("MatPBRRoad"),
            "surface": material("TerrainMaterial"),
            "ground": material("MatTerrainObject"),
            slots[0]["path"]: material("MatPBRMulti")},
        "packages": {"box": {"file": str(model), "path": "box2mat.xob",
                             "name": "box2mat", "materials": slots,
                             "used": used}},
        "models": [
            {"class": "GenericEntity", "model": "box", "materials":
             {slots[1]["name"]: "ground"}, "matrix": matrix}
            for matrix in ([*IDENTITY, 0, 0, 0], turned)],
        "roads": [{"material": "road", "width": 2, "v_scale": 1, "sort": 0,
                   "closed": False, "points":
                   [[-20, 0, -1], [0, 0, 0], [20, 0, 1]]}],
        "terrain": {
            "cell": 2, "min": [0, 0], "start": [50, 20], "count": [5, 5],
            "ocean": 12.5, "tile_cells": 64, "surfaces": [0],
            "materials": ["surface"],
            "tiles": [{"x": 0, "z": 0, "materials": str(tile),
                       "color": None}],
            "heights": [[10 + x * x + 3 * z for x in range(5)]
                        for z in range(5)]},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "구역.blend"
    info = blender.build_region(path, output)
    assert info["counts"] == {
        "Roads": 1, "Powerlines": 0, "Water": 1, "Props": 2}

    result = subprocess.run(
        [blender.find_blender(), "--background", "--factory-startup",
         "--python-exit-code", "1", str(output), "--python-expr",
         CHECK_SCENE], capture_output=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    scene = json.loads(next(
        line for line in result.stdout.splitlines()
        if line.startswith("SCENE:"))[6:])
    # 구역 중심이 원점이고 높이는 그대로다. 맵의 z는 Blender의 y다.
    assert scene["corners"] == [
        [-4, -4, 10], [4, -4, 26], [-4, 4, 22], [4, 4, 38]]
    assert scene["count"] > 20
    assert scene["gaps"] == pytest.approx([0.03, 0.03], abs=1e-3)
    assert scene["up"] > 0
    assert scene["shared"]
    assert scene["matrices"][0] == [
        [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    assert scene["matrices"][1] == [
        [0, 1, 0, 1], [-1, 0, 0, 2], [0, 0, 1, 30], [0, 0, 0, 1]]
    assert scene["water"] == [12.5, 1]
    assert scene["ground"] == ["Terrain_0"]
    assert scene["center"] == [104, 44]
