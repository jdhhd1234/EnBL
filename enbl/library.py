"""등록한 에셋 폴더 목록."""

import json
import os
from pathlib import Path

from enbl import EnblError


def _library_file():
    home = os.environ.get("ENBL_HOME", Path.home() / ".enbl")
    return Path(home) / "library.json"


def load_roots():
    path = _library_file()
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))["roots"]
    except (ValueError, KeyError, TypeError) as error:
        raise EnblError(f"라이브러리 파일이 손상되었습니다: {path}") from error


def _save_roots(roots):
    path = _library_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"roots": roots}, ensure_ascii=False, indent=2)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def add_root(folder):
    root = Path(folder).resolve()
    if not root.is_dir():
        raise EnblError(f"폴더가 아닙니다: {root}")
    roots = load_roots()
    if str(root) not in roots:
        _save_roots([*roots, str(root)])
    return root


def remove_root(folder):
    root = str(Path(folder).resolve())
    roots = load_roots()
    if root not in roots:
        raise EnblError(f"등록되지 않은 폴더입니다: {root}")
    _save_roots([item for item in roots if item != root])
    return root
