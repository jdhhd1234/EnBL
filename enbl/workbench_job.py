"""별도 Workbench를 background로 실행해 맵의 구역을 읽는다."""

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from enbl import EnblError, core

ADDON = Path(__file__).with_name("workbench")
EXECUTABLE = "ArmaReforgerWorkbenchSteamDiag.exe"
TIMEOUT = 600


def find_workbench():
    configured = os.environ.get("ENBL_WORKBENCH")
    base = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
    path = Path(configured) if configured else (
        base / "Steam/steamapps/common/Arma Reforger Tools/Workbench"
        / EXECUTABLE)
    if not path.is_file():
        raise EnblError(
            f"Workbench가 없습니다: {path}\n"
            "Arma Reforger Tools를 설치하거나 ENBL_WORKBENCH에 경로를 지정하세요.")
    return path


def _find_project(world):
    """맵이 들어 있는 애드온 폴더와 GUID를 찾는다. 게임 기본 맵이면 None."""
    for folder in Path(world).parents:
        for project in folder.glob("*.gproj"):
            nodes = core.parse(project)
            for node in nodes[0].get("children", []) if nodes else []:
                if node["type"] == "GUID":
                    return folder, node["values"][0]
    return None


def _prepare_addon(folder, project):
    """추출 스크립트가 든 임시 애드온을 만든다. 맵의 애드온은 바꾸지 않는다."""
    shutil.copytree(ADDON, folder)
    if project:
        settings = folder / "addon.gproj"
        text = settings.read_text(encoding="utf-8")
        settings.write_text(
            text.replace("Dependencies {",
                         f'Dependencies {{\n  "{project[1]}"'),
            encoding="utf-8")


def _read_result(path):
    records = []
    if path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            try:
                records.append(json.loads(line))
            except ValueError:
                break  # 쓰다가 끊긴 줄. 아래에서 end가 없는 것으로 처리한다.
    for record in records:
        if record["type"] == "error":
            raise EnblError(f"Workbench: {record['message']}")
    if not records or records[-1]["type"] != "end":
        raise EnblError("Workbench가 결과를 끝까지 쓰지 못했습니다.")
    return records


def _script_errors(profile):
    lines = []
    for log in profile.glob("logs/*/error.log"):
        text = log.read_text(encoding="utf-8", errors="replace")
        lines += [line for line in text.splitlines()
                  if "SCRIPT" in line and "(E)" in line]
    return lines


def export_region(world, addon_folders, center, size):
    """구역의 기록을 돌려준다. world는 게임 안의 경로나 .ent 파일 경로다."""
    return _run("EnBL_RegionExportPlugin", world, addon_folders, {
        "World": "", "X": center[0], "Z": center[1], "Size": size})


def export_prefab(prefab, addon_folders):
    """프리팹과 자식 엔티티의 기록을 돌려준다. 부모가 자식보다 먼저 온다."""
    return _run("EnBL_PrefabExportPlugin", prefab, addon_folders,
                {"Prefab": ""})


def _run(plugin, source, addon_folders, options):
    """플러그인을 실행한다. 값이 빈 옵션에는 게임 안의 경로를 넣는다."""
    executable = find_workbench()
    project = _find_project(source) if Path(source).is_file() else None
    folders = [str(folder) for folder in addon_folders]
    if project:
        folders.append(str(project[0].parent))
        source = Path(source).relative_to(project[0]).as_posix()

    with tempfile.TemporaryDirectory(
            prefix="enbl-wb-", ignore_cleanup_errors=True) as temporary:
        temporary = Path(temporary)
        profile = temporary / "profile"
        profile.mkdir()
        # 설정 파일을 따로 주면 사용자의 Workbench 설정을 읽지도 쓰지도 않는다.
        (temporary / "settings.ini").touch()
        _prepare_addon(temporary / "addon", project)
        command = [
            str(executable),
            "-gproj", str(temporary / "addon/addon.gproj"),
            "-profile", str(profile),
            "-forceSettings", str(temporary / "settings.ini"),
            "-addonsDir", ",".join(dict.fromkeys(folders)),
            "-noThrow", "-noSound", "-noBackend", "-disableCrashReporter",
            "-noFocus", "-window", "-posX", "-4000", "-posY", "0",
            "-wbModule=ResourceManager", f"-plugin={plugin}",
            *(f"-enbl{name}={source if value == '' else value}"
              for name, value in options.items()),
        ]
        process = subprocess.Popen(
            command, cwd=executable.parent, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + TIMEOUT
            while process.poll() is None:
                time.sleep(0.5)
                # 스크립트가 컴파일되지 않으면 Workbench는 끝나지 않는다.
                errors = _script_errors(profile)
                if any("EnBL_" in line for line in errors):
                    raise EnblError("추출 스크립트 오류:\n" + "\n".join(errors[:5]))
                if time.monotonic() > deadline:
                    raise EnblError(
                        f"Workbench가 {TIMEOUT}초 안에 끝나지 않았습니다.")
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
        return _read_result(profile / "profile/enbl_region.jsonl")
