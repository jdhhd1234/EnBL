import json
import re
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

from enbl import EnblError, assets, blender, core, xob_import

DATA = Path(__file__).parent / "data"
MATERIAL_GUID = "00000000000000A1"
TEXTURE_GUID = "00000000000000B2"


def read_model(name):
    package = core.read_xob((DATA / f"{name}.xob").read_bytes(), name)
    header, _, data = package.partition(b"\n")
    return json.loads(header), data


def txo_rows(name, section):
    """Workbench가 쓴 정답(.txo)에서 LOD 순서대로 숫자 표를 읽는다."""
    text = (DATA / f"{name}.txo").read_text()
    return [
        [[float(v) for v in line.split()] for line in block.split("\n")
         if line.strip()]
        for block in re.findall(r"\$%s \{\n(.*?)\n\s*\}" % section, text,
                                re.DOTALL)
    ]


@pytest.mark.parametrize("name", [
    "quad", "box2mat", "colors", "uv2", "lods", "skinned", "morphs",
])
def test_matches_workbench(name):
    header, data = read_model(name)
    faces = txo_rows(name, "faces")
    assert [lod["triangles"] for lod in header["lods"]] == [
        sum(int(row[1]) - 2 for row in rows) for rows in faces]

    lod = header["lods"][0]
    count, triangles = lod["vertices"], lod["triangles"]
    floats = struct.unpack_from(f"<{count * 6}f", data, triangles * 16)
    points = [floats[i:i + 3] for i in range(0, count * 3, 3)]
    normals = [floats[i:i + 3] for i in range(count * 3, count * 6, 3)]
    # Enfusion (x, y, z)는 Blender (x, z, y)다.
    expected = {(round(x, 3) + 0, round(z, 3) + 0, round(y, 3) + 0)
                for x, y, z, *_ in txo_rows(name, "verts")[0]}
    assert {tuple(round(v, 3) + 0 for v in p) for p in points} == expected

    # 면이 뒤집히지 않았는지: 면의 방향이 저장된 노멀과 같아야 한다.
    indices = struct.unpack_from(f"<{triangles * 3}I", data)
    for i in range(0, len(indices), 3):
        a, b, c = (points[index] for index in indices[i:i + 3])
        u = [b[k] - a[k] for k in range(3)]
        v = [c[k] - a[k] for k in range(3)]
        cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                 u[0] * v[1] - u[1] * v[0])
        normal = normals[indices[i]]
        assert sum(x * y for x, y in zip(cross, normal)) > 0


def test_damaged_xob_is_rejected():
    source = (DATA / "skinned.xob").read_bytes()
    for size in range(0, len(source), 7):
        with pytest.raises(EnblError):
            core.read_xob(source[:size], "cut.xob")
    # 값이 깨져도 강제 종료되지 않고, 오류나 정상 결과로 끝나야 한다.
    for position in range(12, len(source), 23):
        broken = bytearray(source)
        broken[position] ^= 0xFF
        try:
            core.read_xob(bytes(broken), "broken.xob")
        except EnblError as error:
            assert "종료 코드" not in str(error)


def make_edds(pixels):
    """2x2(LZ4)와 1x1(COPY) mipmap을 가진 BGRA8 .edds를 만든다."""
    assert len(pixels) == 16
    header = struct.pack("<4s7I44x", b"DDS ", 124, 0x2100F, 2, 2, 8, 0, 2)
    header += struct.pack("<2I4s5I5I", 32, 0x41, b"\0" * 4, 32, 0xFF0000,
                          0xFF00, 0xFF, 0xFF000000, 0x401008, 0, 0, 0, 0)
    block = b"\xF0\x01" + pixels  # literal 15 + 1개
    big = struct.pack("<2I", len(pixels), len(block) | 0x01000000) + block
    table = struct.pack("<4sI4sI", b"COPY", 4, b"LZ4 ", len(big))
    return header + table + b"\x01\x02\x03\x04" + big


def test_edds_keeps_largest_mipmap():
    pixels = bytes(range(16))
    dds = core.edds_to_dds(make_edds(pixels))
    assert dds[:4] == b"DDS " and struct.unpack_from("<I", dds, 28) == (1,)
    assert dds[128:] == pixels


def test_edds_size_limit():
    dds = core.edds_to_dds(make_edds(bytes(range(16))), 1)
    assert struct.unpack_from("<2I", dds, 12) == (1, 1)
    assert dds[128:] == b"\x01\x02\x03\x04"


def test_lz4_uses_previous_block():
    # 첫 블록은 literal "abcd", 둘째 블록은 앞 블록에서 8바이트를 복사한다.
    blocks = b"\x05\0\0\0\x40abcd" + b"\x05\0\0\x01\x04\x04\0\x10Z"
    source = make_edds(b"x" * 16)[:128 + 12]
    source += struct.pack("<I", 4 + len(blocks)) + b"mip0"
    source += struct.pack("<I", 13) + blocks
    assert core.edds_to_dds(source)[128:] == b"abcdabcdabcdZ"


def write_rdb(path, entries):
    def text(value):
        return struct.pack("<I", len(value) + 1) + value.encode() + b"\0"

    body = struct.pack("<IQI", 7, 0, 0) + struct.pack("<I", len(entries))
    for name, guid in entries.items():
        body += text(name) + struct.pack("<HIQ", 4, 0, int(guid, 16))
    path.write_bytes(
        b"FORM" + struct.pack(">I", len(body) + 4) + b"RDBC" + body)


def write_pak(path, files):
    data, tree = b"", b""
    for name, content in files.items():
        packed = zlib.compress(content)
        tree += bytes([1, len(name)]) + name.encode()
        tree += struct.pack("<3I6x2BI", 20 + len(data), len(packed),
                            len(content), 1, 6, 0)
        data += packed
    tree = b"\0\0" + struct.pack("<I", len(files)) + tree
    chunks = b"DATA" + struct.pack(">I", len(data)) + data
    chunks += b"FILE" + struct.pack(">I", len(tree)) + tree
    path.write_bytes(
        b"FORM" + struct.pack(">I", len(chunks) + 4) + b"PAC1" + chunks)


def test_workbench_pak(tmp_path, capsys):
    (tmp_path / "data.pak").write_bytes((DATA / "probe.pak").read_bytes())
    found = core.scan([tmp_path])
    assert capsys.readouterr().err == "" and found
    for asset in found:
        assert len(assets.read(asset)) == asset["size"]


@pytest.fixture
def pak(tmp_path, monkeypatch):
    """머티리얼을 다른 폴더로 옮긴 뒤 묶은 모드."""
    monkeypatch.setenv("ENBL_HOME", str(tmp_path / "home"))
    folder = tmp_path / "모드"
    folder.mkdir()
    source = (DATA / "skinned.xob").read_bytes()
    reference = re.search(rb"\{[0-9A-F]{16}\}[^\0]*\.emat", source).group()
    source = source.replace(reference[:18], b"{%s}" % MATERIAL_GUID.encode())
    write_pak(folder / "data.pak", {
        "Skinned.xob": source,
        "Moved.emat": b'MatPBRBasic : "Base.emat" {\n RoughnessScale 0.5\n}',
        "Base.emat": b'MatPBRBasic {\n RoughnessScale 0.9\n BCRMap '
                     b'"{%s}Old_BCR.edds"\n NMOMap "{00000000000000C3}'
                     b'No_NMO.edds"\n}' % TEXTURE_GUID.encode(),
        "New_BCR.edds": make_edds(b"\x20\x40\x80\xFF" * 4),
    })
    write_rdb(folder / "resourceDatabase.rdb",
              {"Moved.emat": MATERIAL_GUID, "New_BCR.edds": TEXTURE_GUID})
    return folder


def test_material_inheritance_and_moved_files(pak):
    index = assets.AssetIndex(pak)
    origin = index.find("skinned.xob", ".xob")["path"]
    warnings = []
    material = xob_import.load_material(
        index, "{%s}Old/Place.emat" % MATERIAL_GUID, origin, warnings)
    assert warnings == []
    assert material["properties"]["RoughnessScale"]["values"] == ["0.5"]
    texture = index.resolve(
        material["properties"]["BCRMap"]["values"][0], origin)
    assert texture["path"].endswith("/New_BCR.edds")


CHECK_SCENE = """
import bpy, json
mesh = next(o for o in bpy.data.objects if o.type == "MESH")
bones = next(o for o in bpy.data.objects if o.type == "ARMATURE").data.bones
groups = {g.index: g.name for g in mesh.vertex_groups}
shader = next(n for n in mesh.active_material.node_tree.nodes
              if n.type == "BSDF_PRINCIPLED")
print("SCENE:" + json.dumps({
    "bones": {b.name: [b.parent and b.parent.name, *b.head_local]
              for b in bones},
    "weights": [[round(v.co.z, 3), {groups[g.group]: round(g.weight, 3)
                                    for g in v.groups}]
                for v in mesh.data.vertices],
    "modifier": mesh.modifiers[0].object.type,
    "images": [[i.name, list(i.size), bool(i.packed_file)]
               for i in bpy.data.images],
    "linked": [shader.inputs[n].is_linked
               for n in ("Base Color", "Roughness", "Normal")],
    "views": [a.spaces.active.shading.type for s in bpy.data.screens
              for a in s.areas if a.type == "VIEW_3D"],
    "culled": mesh.active_material.use_backface_culling,
}))
"""


def test_import_into_blender(pak, tmp_path):
    output = tmp_path / "결과.blend"
    with pytest.raises(EnblError, match="등록된 폴더"):
        xob_import.import_xob("Skinned.xob", output)
    model = tmp_path / "Skinned.xob"
    index = assets.AssetIndex(pak)
    model.write_bytes(assets.read(index.find("Skinned.xob", ".xob")))
    (pak / "Skinned.xob").write_bytes(model.read_bytes())

    info = xob_import.import_xob(str(pak / "Skinned.xob"), output)
    assert info["warnings"] == [
        "텍스처를 찾을 수 없음: {00000000000000C3}No_NMO.edds"]

    result = subprocess.run(
        [blender.find_blender(), "--background", "--factory-startup",
         str(output), "--python-expr", CHECK_SCENE],
        capture_output=True, encoding="utf-8", check=True)
    line = next(text for text in result.stdout.splitlines()
                if text.startswith("SCENE:"))
    scene = json.loads(line[6:])
    # .txo 정답: Scene_Root 아래 bone_root는 원점, bone_tip은 그 위 1m.
    assert scene["bones"]["bone_root"] == ["Scene_Root", 0, 0, 0]
    parent, *head = scene["bones"]["bone_tip"]
    assert parent == "bone_root" and head == pytest.approx(
        [0, 0, 1], abs=1e-5)
    # .txo 정답: 아래 정점은 bone_root, 위 정점은 bone_tip에 100%.
    for height, weights in scene["weights"]:
        bone = "bone_tip" if height > 1 else "bone_root"
        assert weights == {bone: 1.0}
    assert scene["modifier"] == "ARMATURE"
    assert scene["images"] == [["New_BCR.dds", [2, 2], True]]
    assert scene["linked"] == [True, True, False]
    assert set(scene["views"]) == {"MATERIAL"} and not scene["culled"]


LEAF_CHECK = """
import sys, bpy
sys.path.insert(0, sys.argv[-1])
from enbl.blender_import import MaterialBuilder
folder = bpy.app.tempdir
textures = []
for slot, name in (("BCRMap", "leaf_BCR"), ("OpacityMap", "leaf_A"),
                   ("NTCMap", "leaf_NTC")):
    image = bpy.data.images.new(name, 4, 4)
    image.filepath_raw, image.file_format = folder + name + ".png", "PNG"
    image.save()
    bpy.data.images.remove(image)
    textures.append({"slot": slot, "file": folder + name + ".png"})
tree = MaterialBuilder({"name": "leaf", "path": "", "values": {},
    "class": "MatPBRTreeCrown", "textures": textures}).build().node_tree
surface = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"
               ).inputs["Surface"].links[0].from_node
print("LEAF:", surface.type, *(
    i.links[0].from_node.type for i in surface.inputs))
"""


def test_leaf_material_is_cut_out_and_translucent():
    result = subprocess.run(
        [blender.find_blender(), "--background", "--factory-startup",
         "--python-exit-code", "1", "--python-expr", LEAF_CHECK, "--",
         str(Path(__file__).parent.parent)],
        capture_output=True, encoding="utf-8")
    assert ("LEAF: MIX_SHADER MATH BSDF_TRANSPARENT MIX_SHADER"
            in result.stdout), result.stdout + result.stderr
