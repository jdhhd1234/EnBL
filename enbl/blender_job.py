"""Blender 내부에서 실행되는 스크립트. enbl.blender가 호출한다."""

import json
import re
import sys

import bpy

EXPORT_TYPES = {"MESH", "EMPTY", "ARMATURE"}


def find_warnings(objects):
    """Enfusion FBX import에서 문제가 되는 항목을 찾는다."""
    warnings = []
    materials = set()
    for obj in objects:
        if re.search(r'[\s/\\<>:"]', obj.name):
            warnings.append(f"오브젝트 이름에 공백/특수문자: {obj.name}")
        if obj.type != "MESH":
            continue
        rotation = obj.matrix_basis.to_euler()
        if any(abs(s - 1) > 1e-4 for s in obj.scale) or any(
            abs(angle) > 1e-4 for angle in rotation
        ):
            warnings.append(f"회전/크기를 apply하지 않음: {obj.name}")
        materials.update(s.material.name for s in obj.material_slots
                         if s.material)
    for name in sorted(materials):
        if re.search(r'[\s/\\<>:".]', name):
            warnings.append(f"머티리얼 이름에 공백/특수문자/점: {name}")
    return warnings


def collect_info():
    objects = list(bpy.context.scene.objects)
    rows = []
    for obj in objects:
        row = {"name": obj.name, "type": obj.type}
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
            row["vertices"] = len(obj.data.vertices)
            row["triangles"] = len(obj.data.loop_triangles)
            row["materials"] = [
                s.material.name for s in obj.material_slots if s.material
            ]
        rows.append(row)
    return {
        "scene": bpy.context.scene.name,
        "objects": rows,
        "images": [i.name for i in bpy.data.images if i.source == "FILE"],
        "warnings": find_warnings(
            [obj for obj in objects if obj.type in EXPORT_TYPES]
        ),
    }


def export(path):
    if not any(o.type == "MESH" for o in bpy.context.scene.objects):
        raise RuntimeError("scene has no mesh to export")
    if path.lower().endswith(".fbx"):
        # Enfusion 문서의 FBX 규칙: custom property 유지, leaf bone 제외,
        # smoothing 정보 포함.
        bpy.ops.export_scene.fbx(
            filepath=path,
            object_types=EXPORT_TYPES,
            use_custom_props=True,
            add_leaf_bones=False,
            mesh_smooth_type="FACE",
        )
    else:
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB")


def main():
    arguments = sys.argv[sys.argv.index("--") + 1:]
    info = collect_info()
    if arguments[0] == "export":
        export(arguments[1])
    # Windows 콘솔 인코딩과 무관하게 ASCII로 내보낸다.
    print("\nENBL_RESULT:" + json.dumps(info), flush=True)


main()
