"""설치된 Blender를 background로 실행한다."""

import json
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

from enbl import EnblError

JOB_SCRIPT = Path(__file__).with_name("blender_job.py")
IMPORT_SCRIPT = Path(__file__).with_name("blender_import.py")
PREFAB_SCRIPT = Path(__file__).with_name("blender_prefab.py")
REGION_SCRIPT = Path(__file__).with_name("blender_region.py")
RESULT_MARK = "ENBL_RESULT:"


def find_blender():
    configured = os.environ.get("ENBL_BLENDER")
    if configured:
        if not Path(configured).is_file():
            raise EnblError(
                f"ENBL_BLENDER에 파일이 없습니다: {configured}")
        return configured

    base = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    installed = sorted(
        (base / "Blender Foundation").glob("Blender */blender.exe"),
        key=lambda path: [
            int(n) for n in re.findall(r"\d+", path.parent.name)
        ],
    )
    if installed:
        return str(installed[-1])
    on_path = shutil.which("blender")
    if on_path:
        return on_path
    raise EnblError("Blender를 찾을 수 없습니다. ENBL_BLENDER에 경로를 지정하세요.")


def _run_job(blend, *arguments):
    return _run_script([str(blend)], JOB_SCRIPT, arguments, blend)


def _run_script(files, script, arguments, name):
    # 남이 만든 .blend의 내장 스크립트가 실행되지 않도록 자동 실행을 끈다.
    command = [
        find_blender(), "--background", "--factory-startup",
        "--disable-autoexec", "--python-exit-code", "1",
        *files, "--python", str(script), "--", *arguments,
    ]
    result = subprocess.run(command, capture_output=True)
    output = result.stdout.decode("utf-8", errors="replace")
    for line in output.splitlines():
        if result.returncode == 0 and line.startswith(RESULT_MARK):
            return json.loads(line[len(RESULT_MARK):])
    errors = result.stderr.decode("utf-8", errors="replace")
    tail = "\n".join((output + errors).strip().splitlines()[-8:])
    raise EnblError(f"Blender 작업 실패: {name}\n{tail}")


def inspect(blend):
    return _run_job(blend, "info")


def export(blend, output, force=False):
    output = Path(output).resolve()
    if output.suffix.lower() not in (".fbx", ".glb"):
        raise EnblError("출력 파일은 .fbx 또는 .glb여야 합니다.")
    with safe_output(output, force) as temporary:
        return _run_job(blend, "export", str(temporary))


def build_scene(manifest, output):
    return _run_script([], IMPORT_SCRIPT, [str(manifest), str(output)],
                       output)


def build_prefab(manifest, output):
    return _run_script([], PREFAB_SCRIPT, [str(manifest), str(output)],
                       output)


def build_region(manifest, output):
    return _run_script([], REGION_SCRIPT, [str(manifest), str(output)],
                       output)


@contextmanager
def safe_output(output, force):
    """실패해도 기존 파일이 망가지지 않도록 임시 파일에 쓴 뒤 바꾼다."""
    if not output.parent.is_dir():
        raise EnblError(f"출력 폴더가 없습니다: {output.parent}")
    if output.exists() and not force:
        raise EnblError(f"이미 있는 파일입니다. 덮어쓰려면 --force: {output}")
    temporary = output.with_name(f"{output.stem}.enbl-tmp{output.suffix}")
    try:
        yield temporary
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
