"""C++ 코어(enbl_core) 호출."""

import json
import os
import subprocess
import sys
from pathlib import Path

from enbl import EnblError

DEFAULT_CORE = (
    Path(__file__).resolve().parent.parent / "build/Release/enbl_core.exe"
)


def _run(arguments, text):
    core = Path(os.environ.get("ENBL_CORE", DEFAULT_CORE))
    if not core.is_file():
        raise EnblError(f"C++ 코어가 없습니다: {core}\n먼저 build.ps1을 실행하세요.")
    result = subprocess.run(
        [str(core), *arguments], input=text, capture_output=True
    )
    message = result.stderr.decode("utf-8", errors="replace").strip()
    if result.returncode != 0:
        raise EnblError(message or f"코어 종료 코드 {result.returncode}")
    if message:
        print(f"경고: {message}", file=sys.stderr)
    return result.stdout


def scan(roots):
    text = "\n".join(str(root) for root in roots)
    output = _run(["scan"], text.encode("utf-8")).decode(errors="replace")
    return [json.loads(line) for line in output.split("\n") if line.strip()]


def parse(path):
    try:
        content = Path(path).read_bytes()
    except OSError as error:
        raise EnblError(f"파일을 읽을 수 없습니다: {error}") from error
    return parse_text(content, path)


def parse_text(content, name):
    return json.loads(
        _run_on(name, "parse", content).decode(errors="replace"))


def read_xob(content, name):
    """JSON 한 줄과 배열 데이터로 된 모델을 돌려준다."""
    return _run_on(name, "xob", content)


def read_anm(content, name):
    """JSON 한 줄과 key 배열로 된 애니메이션을 돌려준다."""
    return _run_on(name, "anm", content)


def edds_to_dds(content, max_size=0):
    """max_size가 0이 아니면 그보다 크지 않은 mipmap을 고른다."""
    return _run(["edds", str(max_size)], content)


def read_terrain(content, name):
    return json.loads(_run_on(name, "terr", content).decode(errors="replace"))


def read_terrain_tile(content, name):
    """u32 한 변 길이와 u16 재질 번호 배열을 돌려준다."""
    return _run_on(name, "ttile", content)


def _run_on(name, command, content):
    try:
        return _run([command], content)
    except EnblError as error:
        raise EnblError(f"{name}: {error}") from error


def call_workbench(port, function, parameters):
    request = {**parameters, "APIFunc": function}
    text = json.dumps(request, ensure_ascii=False).encode("utf-8")
    return json.loads(
        _run(["wb-call", str(port)], text).decode(errors="replace"))
