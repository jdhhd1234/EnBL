import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from enbl import EnblError, blender, core

PROJECT = Path(__file__).resolve().parent.parent
GUID_A = "AAAAAAAAAAAAAAA1"
GUID_B = "BBBBBBBBBBBBBBB2"


def run_cli(home, *arguments):
    return subprocess.run(
        [sys.executable, "-m", "enbl", *map(str, arguments)],
        cwd=PROJECT, env={**os.environ, "ENBL_HOME": str(home)},
        capture_output=True, encoding="utf-8",
    )


@pytest.fixture
def assets(tmp_path):
    folder = tmp_path / "에셋 폴더"
    folder.mkdir()
    (folder / "Box.et").write_text(
        'GenericEntity : "{%s}Base.et" {\n ID "1"\n components {\n'
        '  MeshObject "{%s}" {\n   Material "{%s}재질.emat"\n  }\n }\n}\n'
        % (GUID_B, GUID_B, GUID_A), encoding="utf-8")
    (folder / "재질.emat").write_text("MatPBRBasic {\n}\n", encoding="utf-8")
    (folder / "재질.emat.meta").write_text(
        'MetaFileClass {\n Name "{%s}재질.emat"\n}' % GUID_A,
        encoding="utf-8")
    (folder / "Scene.BLEND").write_bytes(b"BLENDER")
    (folder / "note.txt").write_text("x")
    return folder


def test_parse_tree(tmp_path):
    path = tmp_path / "a.et"
    path.write_text('A B : "p q" {\n v 1 -2.5 "x { \\" }"\n C {\n }\n}\n'
                    'D {\n}\n')
    first, last = core.parse(path)
    assert (first["type"], first["values"], first["parent"]) == (
        "A", ["B"], "p q")
    assert first["children"][0]["values"] == ["1", "-2.5", 'x { " }']
    assert first["children"][1]["children"] == []
    assert last["line"] == 6


@pytest.mark.parametrize("text, message", [
    ("A {\n", "missing '}'"),
    ("A {\n}\n}\n", "line 3: unexpected '}'"),
    ('A {\n v "x\n}\n', "line 2: unterminated"),
])
def test_parse_errors(tmp_path, text, message):
    path = tmp_path / "bad.et"
    path.write_text(text)
    with pytest.raises(EnblError, match=message.replace("}", r"\}")):
        core.parse(path)


def test_scan(assets):
    found = {Path(a["path"]).name: a for a in core.scan([assets, assets])}
    assert set(found) == {"Box.et", "재질.emat", "Scene.BLEND"}
    assert found["재질.emat"]["guid"] == GUID_A
    assert found["Scene.BLEND"]["source"] == "blender"
    # 경로 없는 "{GUID}"는 참조가 아니다.
    assert found["Box.et"]["references"] == [
        "{%s}재질.emat" % GUID_A, "{%s}Base.et" % GUID_B]


def test_cli_library_and_info(tmp_path, assets):
    home = tmp_path / "home"
    assert run_cli(home, "list").returncode == 1
    assert run_cli(home, "add", assets).returncode == 0
    listed = run_cli(home, "list", "--source", "enfusion", "--json")
    assert len(json.loads(listed.stdout)) == 2

    info = json.loads(
        run_cli(home, "info", assets / "Box.et", "--json").stdout)
    paths = [r["path"] for r in info["references"]]
    assert Path(paths[0]) == assets / "재질.emat"
    assert paths[1] is None

    assert run_cli(home, "remove", assets).returncode == 0
    assert run_cli(home, "roots").stdout == ""
    assert (assets / "Box.et").exists()


def test_copied_addon_prefers_own_file(tmp_path, assets):
    for name in ("a", "b", "c"):
        shutil.copytree(assets, tmp_path / "addons" / name)
    home = tmp_path / "home"
    run_cli(home, "add", tmp_path / "addons")
    for name in ("a", "b", "c"):
        folder = tmp_path / "addons" / name
        info = json.loads(
            run_cli(home, "info", folder / "Box.et", "--json").stdout)
        assert Path(info["references"][0]["path"]) == folder / "재질.emat"


def _read_string(stream):
    return stream.read(struct.unpack("<I", stream.read(4))[0])


def test_workbench_protocol():
    server = socket.create_server(("127.0.0.1", 0))
    received = []

    def serve():
        connection, _ = server.accept()
        with connection, connection.makefile("rb") as stream:
            received.append(struct.unpack("<I", stream.read(4))[0])
            received.extend(_read_string(stream) for _ in range(3))
            reply = b"".join(struct.pack("<I", len(t)) + t
                             for t in (b"Ok", '{"이름":1}'.encode()))
            for i in range(len(reply)):  # 조각난 응답도 합쳐야 한다.
                connection.sendall(reply[i:i + 1])

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    with server:
        port = server.getsockname()[1]
        response = core.call_workbench(port, "OpenResource", {"R": "한글"})
        thread.join(5)
    assert received[:3] == [1, b"EnBL", b"JsonRPC"]
    assert json.loads(received[3]) == {"R": "한글", "APIFunc": "OpenResource"}
    assert response == {"error_code": "Ok", "payload": '{"이름":1}'}


def test_workbench_not_running():
    with socket.socket() as unused:  # bind만 하고 listen하지 않는다.
        unused.bind(("127.0.0.1", 0))
        with pytest.raises(EnblError, match="cannot connect"):
            core.call_workbench(unused.getsockname()[1], "X", {})


@pytest.fixture(scope="module")
def blend_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("blend") / "큐브.blend"
    code = (
        "import bpy; bpy.data.objects['Cube'].scale.x = 2; "
        f"bpy.ops.wm.save_as_mainfile(filepath={str(path)!r})"
    )
    subprocess.run([blender.find_blender(), "--background",
                    "--factory-startup", "--python-expr", code],
                   check=True, capture_output=True)
    return path


@pytest.mark.parametrize("suffix, magic", [
    (".fbx", b"Kaydara FBX Binary"), (".glb", b"glTF"),
])
def test_blender_export(blend_file, tmp_path, suffix, magic):
    output = tmp_path / f"결과{suffix}"
    info = blender.export(blend_file, output)
    cube = next(o for o in info["objects"] if o["name"] == "Cube")
    assert (cube["vertices"], cube["triangles"]) == (8, 12)
    assert any("Cube" in warning for warning in info["warnings"])
    assert output.read_bytes().startswith(magic)
    assert list(tmp_path.iterdir()) == [output]
    with pytest.raises(EnblError, match="--force"):
        blender.export(blend_file, output)


def test_failed_export_keeps_old_file(tmp_path):
    broken = tmp_path / "broken.blend"
    broken.write_bytes(b"not a blend")
    output = tmp_path / "old.fbx"
    output.write_bytes(b"old")
    with pytest.raises(EnblError):
        blender.export(broken, output, force=True)
    assert output.read_bytes() == b"old"
