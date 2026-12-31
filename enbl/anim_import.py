""".anm 애니메이션과 애니메이션 세트(.asi, .aw)를 Blender용으로 준비한다."""

from pathlib import Path, PurePosixPath

from enbl import EnblError, assets, core


def _find_nodes(nodes, kind):
    for node in nodes:
        if node["type"] == kind:
            yield node
        yield from _find_nodes(node.get("children", []), kind)


def _parse(asset):
    return core.parse_text(assets.read(asset), asset["path"])


def _set_lines(index, asset, warnings):
    """세트의 줄마다 (이름, .anm 에셋)을 돌려준다."""
    for line in _find_nodes(_parse(asset), "AnimSetInstanceSource_Line"):
        for item in _find_nodes(line.get("children", []), "Resource"):
            reference = "".join(item["values"][:1])
            if not reference:
                continue
            clip = index.resolve(reference, asset["path"])
            if clip is None:
                warnings.append(f"애니메이션을 찾을 수 없음: {reference}")
                continue
            yield "".join(line["values"][:1]), clip


def _workspace_sets(index, asset, warnings):
    """작업 공간(.aw)이 쓰는 세트를 돌려준다."""
    for group in _find_nodes(_parse(asset), "AnimSetInstances"):
        for item in group.get("children", []):
            found = index.resolve(item["type"], asset["path"])
            if found is None:
                warnings.append(
                    f"애니메이션 세트를 찾을 수 없음: {item['type']}")
            else:
                yield found


def load_clips(index, names, folder, warnings):
    """이름으로 받은 애니메이션을 folder에 변환해 두고 목록을 돌려준다.

    세트의 여러 줄이 같은 .anm을 쓰면 한 번만 변환하고 줄 이름을 모은다.
    """
    found = {}

    def add(asset, line=None):
        clip = found.setdefault(asset["path"], {"asset": asset, "lines": []})
        if line:
            clip["lines"].append(line)

    for name in names:
        suffix = Path(name).suffix.lower()
        if suffix not in (".anm", ".asi", ".aw"):
            raise EnblError(
                f"애니메이션은 .anm, .asi, .aw만 읽을 수 있습니다: {name}")
        path = Path(name).resolve()
        asset = index.find(
            path.as_posix() if path.is_file() else name, suffix)
        if suffix == ".anm":
            add(asset)
            continue
        sets = [asset]
        if suffix == ".aw":
            sets = _workspace_sets(index, asset, warnings)
        for item in sets:
            for line, clip in _set_lines(index, item, warnings):
                add(clip, line)

    clips = []
    for path, clip in found.items():
        try:
            package = core.read_anm(assets.read(clip["asset"]), path)
        except EnblError as error:
            warnings.append(f"애니메이션을 읽을 수 없음: {error}")
            continue
        file = folder / f"clip{len(clips)}.bin"
        file.write_bytes(package)
        clips.append({"file": str(file), "name": PurePosixPath(path).stem,
                      "source": path, "lines": clip["lines"]})
    return clips
