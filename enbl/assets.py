"""등록한 폴더와 .pak에서 에셋을 찾고 읽는다."""

import re
import zlib
from pathlib import Path

from enbl import EnblError, core, library


def closeness(left, right):
    shared = 0
    for a, b in zip(Path(left).parts, Path(right).parts):
        if a != b:
            break
        shared += 1
    return shared


class AssetIndex:
    """참조("{GUID}경로")를 실제 에셋으로 바꾼다."""

    def __init__(self, extra_folder=None):
        roots = library.load_roots()
        if extra_folder:
            roots = [str(extra_folder), *roots]
        if not roots:
            raise EnblError(
                "등록된 폴더가 없습니다. 먼저: enbl add 폴더"
            )
        self.roots = [Path(root) for root in roots]
        self.assets = core.scan(roots)
        self._by_guid = {}
        self._by_path = {}
        for asset in self.assets:
            if asset["guid"]:
                self._by_guid.setdefault(
                    asset["guid"].upper(), []).append(asset)
            if "pak" in asset:
                inner = asset["path"][len(asset["pak"]) + 1:].lower()
                self._by_path.setdefault(inner, []).append(asset)

    def resolve(self, reference, origin):
        """origin이 가리키는 에셋을 찾는다. 없으면 None.

        같은 에셋이 여러 애드온에 있으면 origin과 가장 가까운 것을 고른다.
        """
        match = re.match(r"\{([0-9A-Fa-f]{16})\}(.*)", reference, re.DOTALL)
        guid, path = match.groups() if match else ("", reference)
        # 에셋을 옮기면 경로는 낡은 값이 되므로 GUID로 먼저 찾는다.
        for found in (self._by_guid.get(guid.upper(), []),
                      self._by_path.get(path.replace("\\", "/").lower(), [])):
            # 모드는 게임 에셋을 같은 경로로 덮어쓰며 원본을 부모로 가리킨다.
            found = [asset for asset in found if asset["path"] != origin]
            if found:
                return max(found,
                           key=lambda a: closeness(a["path"], origin))
        return None

    def addon_folders(self):
        """등록한 폴더 중 애드온이 들어 있는 폴더를 돌려준다."""
        return [root for root in self.roots
                if next(root.glob("*/*.gproj"), None)]

    def find(self, name, extension):
        """경로 전체나 끝부분으로 에셋 하나를 찾는다."""
        wanted = name.replace("\\", "/").lower()
        found = [
            asset for asset in self.assets
            if asset["path"].lower().endswith(extension)
            and (asset["path"].lower() == wanted
                 or asset["path"].lower().endswith("/" + wanted))
        ]
        if len(found) == 1:
            return found[0]
        if not found:
            raise EnblError(f"에셋을 찾을 수 없습니다: {name}")
        paths = "\n".join(f"  {asset['path']}" for asset in found[:10])
        raise EnblError(
            f"같은 이름이 {len(found)}개입니다. 전체 경로를 쓰세요:\n{paths}"
        )


def read(asset):
    """에셋의 내용을 읽는다."""
    try:
        if "pak" not in asset:
            return Path(asset["path"]).read_bytes()
        with open(asset["pak"], "rb") as file:
            file.seek(asset["offset"])
            data = file.read(asset["packed_size"])
        if asset["compressed"]:
            data = zlib.decompress(data)
    except (OSError, zlib.error) as error:
        raise EnblError(f"에셋을 읽을 수 없습니다: {asset['path']}: {error}"
                        ) from error
    if len(data) != asset["size"]:
        raise EnblError(f"에셋 크기가 다릅니다: {asset['path']}")
    return data
