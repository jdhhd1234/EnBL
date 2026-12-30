"""설치된 Blender를 background로 실행한다."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from enbl import EnblError

JOB_SCRIPT = Path(__file__).with_name("blender_job.py")
RESULT_MARK = "ENBL_RESULT:"


def find_blender():
    configured = os.environ.get("ENBL_BLENDER")
    if configured:
        if not Path(configured).is_file():
            raise EnblError(f"ENBL_BLENDER 경로에 파일이 없습니다: {configured}")
        return configured

    base = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    installed = sorted(
        (base / "Blender Foundation").glob("Blender */blender.exe"),
        key=lambda path: [int(n) for n in re.findall(r"\d+", path.parent.name)],
    )
    if installed:
        return str(installed[-1])
    on_path = shutil.which("blender")
    if on_path:
        return on_path
    raise EnblError("Blender를 찾을 수 없습니다. ENBL_BLENDER에 경로를 지정하세요.")


def _run_job(blend, *arguments):
    # 남이 만든 .blend의 내장 스크립트가 실행되지 않도록 자동 실행을 끈다.
    command = [
        find_blender(), "--background", "--factory-startup",
        "--disable-autoexec", "--python-exit-code", "1",
        str(blend), "--python", str(JOB_SCRIPT), "--", *arguments,
    ]
    result = subprocess.run(command, capture_output=True)
    output = result.stdout.decode("utf-8", errors="replace")
    for line in output.splitlines():
        if result.returncode == 0 and line.startswith(RESULT_MARK):
            return json.loads(line[len(RESULT_MARK):])
    errors = result.stderr.decode("utf-8", errors="replace")
    tail = "\n".join((output + errors).strip().splitlines()[-8:])
    raise EnblError(f"Blender 작업 실패: {blend}\n{tail}")


def inspect(blend):
    return _run_job(blend, "info")


def export(blend, output, force=False):
    output = Path(output).resolve()
    if output.suffix.lower() not in (".fbx", ".glb"):
        raise EnblError("출력 파일은 .fbx 또는 .glb여야 합니다.")
    if not output.parent.is_dir():
        raise EnblError(f"출력 폴더가 없습니다: {output.parent}")
    if output.exists() and not force:
        raise EnblError(f"이미 있는 파일입니다. 덮어쓰려면 --force: {output}")

    # 실패해도 기존 파일이 망가지지 않도록 임시 파일에 쓴 뒤 바꾼다.
    temporary = output.with_name(f"{output.stem}.enbl-tmp{output.suffix}")
    try:
        info = _run_job(blend, "export", str(temporary))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return info
