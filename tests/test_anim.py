import json
import re
import struct
import subprocess
from pathlib import Path

import pytest

from enbl import (EnblError, assets, blender, core, library, prefab_import,
                  workbench_job, xob_import)
from enbl.anim_import import load_clips
from test_xob import write_pak

DATA = Path(__file__).parent / "data"
ROOT = str(Path(__file__).parent.parent)
PROBES = ("p_tqs", "p_two", "p_diff", "p_shortarc")
R = 0.5 ** 0.5
SAME = [1, 0, 0, 0, 1, 0, 0, 0, 1]


def read_clip(name):
    """뼈마다 [이동, 회전, 크기]의 {프레임: 값}을 돌려준다."""
    package = core.read_anm((DATA / f"{name}.anm").read_bytes(), name)
    header, _, data = package.partition(b"\n")
    header = json.loads(header)
    offset = 0
    for bone in header["bones"]:
        bone["tracks"] = []
        for count, width in zip(bone["keys"], (3, 4, 3)):
            frames = struct.unpack_from(f"<{count}I", data, offset)
            values = struct.unpack_from(
                f"<{count * width}f", data, offset + count * 4)
            offset += count * 4 * (width + 1)
            bone["tracks"].append({
                frame: pytest.approx(values[i * width:(i + 1) * width],
                                     abs=1e-4)
                for i, frame in enumerate(frames)})
    assert offset == len(data)
    return header


def test_matches_animation_source():
    """정답은 Workbench에 넣은 .txa의 값이다. Blender 축으로 바꿔 비교한다."""
    clip = read_clip("p_tqs")
    assert (clip["frames"], clip["fps"]) == (3, 30)
    assert clip["bones"][0]["tracks"] == [
        {0: (0, 0, 0), 1: (1, 3, 2), 2: (3, 1, 2)},
        {0: (0, 0, 0, 1), 1: (0, 0, -R, R), 2: (-R, 0, 0, R)},
        {0: (1, 1, 1), 1: (2, 2, 2), 2: (1, 4, 2)}]

    first, second = read_clip("p_two")["bones"]
    assert (first["name"], second["name"]) == ("a", "c")
    assert first["tracks"][0] == {0: (0, 0, 0), 1: (0, 0, 1)}
    assert second["tracks"][0] == {0: (0, 0, 0), 1: (0, 2, 0)}

    bone = read_clip("p_diff")["bones"][0]
    assert bone["additive"] and bone["tracks"][0] == {}


def test_damaged_animation_is_rejected():
    source = (DATA / "p_tqs.anm").read_bytes()
    for size in range(0, len(source), 3):
        with pytest.raises(EnblError):
            core.read_anm(source[:size], "cut.anm")
    # 값이 깨져도 강제 종료되지 않고, 오류나 정상 결과로 끝나야 한다.
    for position in range(len(source)):
        broken = bytearray(source)
        broken[position] ^= 0xFF
        try:
            core.read_anm(bytes(broken), "broken.anm")
        except EnblError as error:
            assert "종료 코드" not in str(error)


@pytest.fixture
def mod(tmp_path, monkeypatch):
    folder = tmp_path / "모드"
    folder.mkdir()
    files = {name: (DATA / name).read_bytes() for name in (
        *(f"{name}.anm" for name in PROBES), "skinned.xob", "quad.xob")}
    lines = "".join(
        f'  AnimSetInstanceSource_Line "{line}" {{\n   Resource '
        f'"{{00000000000000A{i}}}{name}.anm"\n  }}\n'
        for i, (line, name) in enumerate((
            ("Erc.Fire", "p_tqs"), ("Pne.Fire", "p_tqs"), ("Idle", "p_two"),
            ("Lost", "no_file"))))
    files["gun.asi"] = (
        "AnimSetInstanceSource {\n Lines {\n%s }\n}" % lines).encode()
    files["gun.aw"] = (
        b'BaseSource {\n AnimSetInstances {\n'
        b'  "{00000000000000B1}gun.asi"\n  "{00000000000000B2}none.asi"\n'
        b' }\n}')
    files["gun.et"] = b"GenericEntity {\n}"
    files["Eyes.emat"] = b"MatPBRBasic {\n RoughnessScale 0.5\n"
    write_pak(folder / "data.pak", files)
    monkeypatch.setattr(library, "load_roots", lambda: [str(folder)])
    return folder


def test_animation_sets(mod, tmp_path):
    index = assets.AssetIndex()
    for name, missing in (("gun.asi", 1), ("gun.aw", 2)):
        warnings = []
        clips = load_clips(index, [name], tmp_path, warnings)
        assert [(c["name"], c["lines"]) for c in clips] == [
            ("p_tqs", ["Erc.Fire", "Pne.Fire"]), ("p_two", ["Idle"])]
        assert len(warnings) == missing, warnings
        assert all(Path(c["file"]).stat().st_size for c in clips)
    with pytest.raises(EnblError, match=r"\.anm"):
        load_clips(index, ["gun.et"], tmp_path, [])


def test_material_without_closing_brace(mod):
    warnings = []
    material = xob_import.load_material(
        assets.AssetIndex(), "Eyes.emat", "", warnings)
    assert warnings == []
    assert material["properties"]["RoughnessScale"]["values"] == ["0.5"]


def part(model, parent, position=(0, 0, 0), bone="", visible=True,
         local=(0, 0, 0)):
    return {"type": "part", "class": "GenericEntity", "prefab": "",
            "model": model, "parent": parent, "bone": bone,
            "visible": visible, "matrix": [*SAME, *position],
            "local": [*SAME, *local], "materials": {}}


def test_shown_parts():
    parts = prefab_import.shown_parts([
        part("", -1), part("a.xob", 0), part("", 0, visible=False),
        part("pocket.xob", 2), part("", 0), part("b.xob", 4),
        part("chair.xob", -1), part("", 0)])
    assert [(p["model"], p["parent"]) for p in parts] == [
        ("", -1), ("a.xob", 0), ("", 0), ("b.xob", 2), ("chair.xob", 0)]


def run_blender(script, *args):
    result = subprocess.run(
        [blender.find_blender(), "--background", "--factory-startup",
         *args, "--python-exit-code", "1", "--python-expr", script,
         "--", ROOT, *map(str, (DATA,))],
        capture_output=True, encoding="utf-8")
    found = re.search("^CHECK:(.*)$", result.stdout, re.MULTILINE)
    assert found, result.stdout + result.stderr
    return json.loads(found[1])


CHECK_PREFAB = """
import bpy, json
bpy.context.view_layer.update()
print("CHECK:" + json.dumps({
    o.name: [o.type, o.parent and o.parent.name, o.parent_bone,
             [round(v, 3) for v in o.matrix_world.translation],
             [m.object.name for m in o.modifiers]]
    for o in bpy.data.objects}))
"""


def test_prefab_into_blender(mod, tmp_path, monkeypatch):
    """0 본체, 1 뼈에 붙은 부품, 2 같은 골격의 옷, 3 부모 없는 가구."""
    monkeypatch.setattr(workbench_job, "export_prefab", lambda *_: [
        part("skinned.xob", -1),
        part("quad.xob", 0, (9, 9, 9), "bone_tip", local=(0, 0, 2)),
        part("skinned.xob", 0),
        part("quad.xob", -1, (1, 2, 3)),
        {**part("", 0), "class": "LightEntity"}, {"type": "end"}])
    output = tmp_path / "gun.blend"
    info = prefab_import.import_prefab(
        "gun.et", output, clips=["p_tqs.anm"],
        report=lambda _: None)
    assert (info["parts"], info["meshes"]) == (4, 2)
    assert info["skipped"] == {"LightEntity": 1}
    assert info["clips"] == [] and any(
        "맞는 뼈가 없어" in text for text in info["warnings"])

    scene = run_blender(CHECK_PREFAB, str(output))
    rig = "skinned_Armature"
    # 옷은 새 골격을 만들지 않고 몸의 골격으로 움직인다.
    assert [n for n, o in scene.items() if o[0] == "ARMATURE"] == [rig]
    assert scene["skinned"][4] == scene["skinned.001"][4] == [rig]
    # bone_tip은 높이 1m에서 앞(Y)이 위를 본다. 부품은 뼈 기준 위치를 쓴다.
    assert scene["quad"][1:4] == [rig, "bone_tip", [0, 0, 3]]
    assert scene["quad.001"][1:4] == [rig, "", [1, 3, 2]]


CHECK_POSE = """
import sys, json, bpy, math
from pathlib import Path
from mathutils import Matrix, Quaternion
sys.path.insert(0, sys.argv[-2])
from enbl import core
from enbl.blender_anim import add_clips
from enbl.blender_import import build_armature
half = math.sqrt(0.5)
rig, _ = build_armature("rig", [
    {"name": "root", "parent": -1, "translation": [0, 0, 1],
     "rotation": [half, 0, 0, half]},
    {"name": "B", "parent": 0, "translation": [0, 1, 0],
     "rotation": [0, half, 0, half]}], bpy.context.collection)
rest = rig.data.bones["root"].matrix_local.inverted() @ (
    rig.data.bones["B"].matrix_local)
worst = {}
for name in ("p_tqs", "p_diff", "p_shortarc"):
    file = Path(bpy.app.tempdir) / name
    file.write_bytes(core.read_anm(
        Path(sys.argv[-1], name + ".anm").read_bytes(), name))
    rig.animation_data_clear()
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix()
    rows, warnings = add_clips([{"file": str(file), "name": name,
                                 "source": name, "lines": []}], [rig])
    assert len(rows) == 1 and not warnings
    turn = Quaternion((half, 0, 0, -half))
    expected = {
        "p_tqs": {1: Matrix.LocRotScale((1, 3, 2), turn, (2, 2, 2))},
        "p_diff": {1: rest @ turn.to_matrix().to_4x4()},
        # 두 key 사이는 짧은 쪽으로 일정하게 돈다.
        "p_shortarc": {f: Matrix.Rotation(math.radians(20 * f), 4, "Z")
                       for f in range(9)},
    }[name]
    for frame, matrix in expected.items():
        bpy.context.scene.frame_set(frame)
        bones = rig.pose.bones
        pose = bones["root"].matrix.inverted() @ bones["B"].matrix
        worst[name] = max(worst.get(name, 0), *(
            abs(pose[i][j] - matrix[i][j])
            for i in range(4) for j in range(4)))
print("\\nCHECK:" + json.dumps(worst))
"""


def test_pose_matches_engine_rules():
    """값은 부모 뼈 기준이고, 가산 클립은 기본 자세 위에 더한다."""
    worst = run_blender(CHECK_POSE)
    assert len(worst) == 3 and max(worst.values()) < 1e-3, worst


CHECK_FACE = """
import sys, json
import numpy as np
sys.path.insert(0, sys.argv[-2])
from enbl.blender_import import MaterialBuilder, healthy_triangles
folder = "Assets/Characters/Heads/"
materials = [{"enfusion_material": folder + n + ".emat"} for n in
             ("Head", "Brow", "Head_wound", "Brow")]
lod = {"triangle_materials": np.array([0, 1, 2, 3, 0])}
def role(kind, **values):
    entry = {"class": kind, "name": "", "values": values, "textures": [],
             "path": ""}
    return MaterialBuilder(entry).find_role({"slot": "OpacityMap"})
print("\\nCHECK:" + json.dumps([
    healthy_triangles(lod, materials).tolist(),
    healthy_triangles(lod, materials[:2]).tolist(),
    role("MatPBRSkinProfile"), role("MatPBRBasic", BlendMode=["None"]),
    role("MatPBRBasic", AlphaTest=["0.5"]),
    role("MatPBRBasic", BlendMode=["AlphaBlend"]), role("MatPBRTreeCrown")]))
"""


def test_character_face_is_whole():
    assert run_blender(CHECK_FACE) == [
        [True, True, False, False, True], [True] * 5,
        None, None, "opacity", "opacity", "opacity"]
