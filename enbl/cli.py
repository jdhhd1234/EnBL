"""EnBL 명령줄 화면."""

import argparse
import json
import sys
from pathlib import Path

from enbl import (EnblError, assets, blender, core, library, prefab_import,
                  region_import, xob_import)

TEXT_ASSETS = {".et", ".emat", ".conf", ".layer", ".ent",
               ".asi", ".aw"}


def _print_json(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _scan_library():
    roots = library.load_roots()
    if not roots:
        raise EnblError("등록된 폴더가 없습니다. 먼저: enbl add 폴더")
    return core.scan(roots)


def _add(args):
    print(f"등록: {library.add_root(args.folder)}")


def _remove(args):
    print(f"등록 해제: {library.remove_root(args.folder)} (파일은 그대로 있음)")


def _roots(args):
    for root in library.load_roots():
        print(root)


def _list(args):
    word = (args.search or "").lower()
    assets = [
        asset for asset in _scan_library()
        if (not args.source or asset["source"] == args.source)
        and (not args.kind or asset["kind"] == args.kind)
        and word in asset["path"].lower()
    ]
    if args.json:
        _print_json(assets)
        return
    for asset in assets:
        print(f"{asset['source']:<9} {asset['kind']:<9} {asset['path']}")
        if asset["error"]:
            print(f"경고: {asset['path']}: {asset['error']}", file=sys.stderr)
    print(f"총 {len(assets)}개")


def _print_tree(nodes, depth=0):
    for node in nodes:
        text = " ".join([node["type"], *node["values"]])
        if node["parent"]:
            text += f" : {node['parent']}"
        print("  " * depth + text)
        _print_tree(node.get("children", []), depth + 1)


def _find_references(path):
    """에셋의 참조를 찾고, 등록한 폴더 안에 있으면 실제 경로를 붙인다."""
    index = assets.AssetIndex(path.parent)
    own = index.find(path.as_posix(), path.suffix.lower())
    found = [(name, index.resolve(name, own["path"]))
             for name in own["references"]]
    return [{"name": name, "path": asset and asset["path"]}
            for name, asset in found]


def _info(args):
    path = Path(args.asset).resolve()
    if not path.is_file():
        raise EnblError(f"파일이 없습니다: {path}")
    suffix = path.suffix.lower()

    if suffix == ".blend":
        info = blender.inspect(path)
        if args.json:
            _print_json(info)
            return
        print(f"Scene: {info['scene']}")
        for item in info["objects"]:
            line = f"  {item['type']:<9} {item['name']}"
            if item["type"] == "MESH":
                materials = ", ".join(item["materials"]) or "없음"
                line += (f"  정점 {item['vertices']}, 삼각형 "
                         f"{item['triangles']}, 머티리얼: {materials}")
            print(line)
        print(f"Texture: {', '.join(info['images']) or '없음'}")
        _print_warnings(info)
    elif suffix in TEXT_ASSETS:
        tree = core.parse(path)
        references = _find_references(path)
        if args.json:
            _print_json({"tree": tree, "references": references})
            return
        _print_tree(tree)
        print("\n참조:")
        for reference in references:
            place = reference["path"] or "등록한 폴더에 없음"
            print(f"  {reference['name']}\n    -> {place}")
    else:
        raise EnblError(f"아직 내용을 읽을 수 없는 형식입니다: {suffix}")


def _print_warnings(info):
    for warning in info["warnings"]:
        print(f"경고: {warning}", file=sys.stderr)


def _export(args):
    source = Path(args.blend).resolve()
    if source.suffix.lower() != ".blend" or not source.is_file():
        raise EnblError(f".blend 파일이 아닙니다: {source}")
    info = blender.export(source, args.output, args.force)
    if args.output.lower().endswith(".fbx"):
        _print_warnings(info)
    print(f"완료: {Path(args.output).resolve()}")


def _import(args):
    if args.asset.lower().endswith(".et"):
        info = prefab_import.import_prefab(
            args.asset, args.output, args.force, args.anim)
        print(f"부품 {info['parts']}개, 모델 종류 {info['meshes']}개, "
              f"뼈 {info['bones']}개, 머티리얼 {len(info['materials'])}개, "
              f"텍스처 {len(info['images'])}개")
        _print_skipped(info)
    else:
        info = xob_import.import_xob(
            args.asset, args.output, args.force, args.anim)
        for lod in info["lods"]:
            print(f"{lod['name']}  정점 {lod['vertices']}, "
                  f"삼각형 {lod['triangles']}")
        print(f"뼈 {len(info['bones'])}개, "
              f"머티리얼 {len(info['materials'])}개, "
              f"텍스처 {len(info['images'])}개, morph {len(info['morphs'])}개")
    for clip in info["clips"]:
        print(f"{clip['name']}  {clip['frames']}프레임, 뼈 {clip['bones']}개 "
              f"-> {clip['armature']}")
    _print_warnings(info)
    print(f"완료: {Path(args.output).resolve()}")


def _print_skipped(info):
    if info["skipped"]:
        skipped = ", ".join(f"{name} {count}개" for name, count
                            in info["skipped"].most_common())
        print(f"가져오지 않은 것: {skipped}")


def _map(args):
    info = region_import.import_region(
        args.world, args.at, args.size, args.output, args.force,
        args.texture_size)
    for name, count in info["counts"].items():
        print(f"{name}  {count}개")
    print(f"모델 종류 {info['meshes']}개, 머티리얼 {info['materials']}개, "
          f"텍스처 {info['images']}개")
    _print_skipped(info)
    _print_warnings(info)
    print(f"완료: {Path(args.output).resolve()}\n텍스처: {info['textures']}")


def _workbench(args):
    try:
        parameters = json.loads(args.parameters)
    except ValueError as error:
        raise EnblError(f"JSON이 잘못되었습니다: {error}") from error
    if not isinstance(parameters, dict):
        raise EnblError("파라미터는 JSON 객체여야 합니다.")
    response = core.call_workbench(args.port, args.function, parameters)
    print(f"{response['error_code']}\n{response['payload']}")


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="enbl", description="Blender와 Enfusion 에셋을 함께 다룹니다."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="에셋 폴더 등록")
    add.add_argument("folder")
    add.set_defaults(run=_add)

    remove = commands.add_parser("remove", help="폴더 등록 해제")
    remove.add_argument("folder")
    remove.set_defaults(run=_remove)

    roots = commands.add_parser("roots", help="등록한 폴더 보기")
    roots.set_defaults(run=_roots)

    listing = commands.add_parser("list", help="에셋 목록과 검색")
    listing.add_argument("search", nargs="?", help="경로에 포함된 단어")
    listing.add_argument(
        "--source", choices=["enfusion", "blender", "exchange"]
    )
    listing.add_argument("--kind", choices=[
        "prefab", "material", "config", "layer", "world", "model",
        "texture", "scene", "animation",
    ])
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(run=_list)

    info = commands.add_parser("info", help="에셋 내용과 참조 보기")
    info.add_argument("asset")
    info.add_argument("--json", action="store_true")
    info.set_defaults(run=_info)

    export = commands.add_parser("export", help=".blend를 FBX/GLB로 변환")
    export.add_argument("blend")
    export.add_argument("output", help=".fbx(Enfusion용) 또는 .glb")
    export.add_argument("--force", action="store_true", help="덮어쓰기")
    export.set_defaults(run=_export)

    importer = commands.add_parser(
        "import", help=".xob나 .et를 텍스처, 골격과 함께 .blend로 변환")
    importer.add_argument("asset", help=".xob, .et 경로 또는 경로의 끝부분")
    importer.add_argument("output", help="저장할 .blend")
    importer.add_argument(
        "--anim", nargs="+", default=[], metavar="ANIM",
        help="함께 넣을 애니메이션: .anm, 또는 세트 .asi, .aw")
    importer.add_argument("--force", action="store_true", help="덮어쓰기")
    importer.set_defaults(run=_import)

    region = commands.add_parser(
        "map", help="맵의 구역을 지형, 에셋과 함께 .blend로 변환")
    region.add_argument("world", help="맵 이름이나 .ent 경로. 예: Everon")
    region.add_argument("output", help="저장할 .blend")
    region.add_argument("--at", nargs=2, type=float, required=True,
                        metavar=("X", "Z"), help="구역 중심의 맵 좌표(m)")
    region.add_argument("--size", type=float, default=200,
                        help="정사각형 한 변의 길이(m). 기본 200")
    region.add_argument("--texture-size", type=int, default=1024,
                        help="텍스처 최대 해상도. 기본 1024")
    region.add_argument("--force", action="store_true", help="덮어쓰기")
    region.set_defaults(run=_map)

    workbench = commands.add_parser("wb", help="실행 중인 Workbench 호출")
    workbench.add_argument(
        "function", nargs="?", default="IsWorkbenchRunning"
    )
    workbench.add_argument("parameters", nargs="?", default="{}",
                           help="JSON 객체")
    workbench.add_argument("--port", type=int, default=5775)
    workbench.set_defaults(run=_workbench)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    args = _build_parser().parse_args(argv)
    try:
        args.run(args)
    except EnblError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 1
    return 0
