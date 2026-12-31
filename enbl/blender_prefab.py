"""Blender 내부에서 프리팹을 부품 계층 그대로 조립하는 스크립트."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enbl.blender_anim import add_clips  # noqa: E402
from enbl.blender_import import (  # noqa: E402
    MaterialBuilder, add_skin, bone_rotation, build_armature,
    show_materials)
from enbl.blender_region import (  # noqa: E402
    ModelLibrary, new_collection, object_matrix, read_package)

REST_TOLERANCE = 0.01  # m


class PrefabBuilder:
    """부품마다 물체를 만든다. 움직이는 뼈가 있는 모델은 armature도 만든다."""

    def __init__(self, manifest, library, collection):
        self.parts = manifest["parts"]
        self.packages = manifest["packages"]
        self.library = library
        self.collection = collection
        self.worlds = [object_matrix(p["matrix"]) for p in self.parts]
        self.anchors = {}  # 자식 부품이 붙을 물체
        self.rigs = {}     # 그 부품을 움직이는 armature
        self.armatures = []

    def build(self):
        for index in range(len(self.parts)):
            self.anchor(index)
        return self.armatures

    def anchor(self, index):
        """부모가 목록 뒤쪽에 있을 수도 있어 필요할 때 먼저 만든다."""
        if index not in self.anchors:
            parent = self.parts[index]["parent"]
            if parent >= 0:
                self.anchor(parent)
            self.anchors[index] = self.build_part(index, parent)
        return self.anchors[index]

    def build_part(self, index, parent):
        part = self.parts[index]
        rig = self.rigs.get(parent)
        if part["model"] not in self.packages:
            self.rigs[index] = rig if part["bone"] == "" else None
            return self.add(part["name"], None, index, parent)

        mesh = self.library.find(part)
        header, lods = read_package(self.packages[part["model"]])
        lod = lods[0]
        if not lod["skinned"] or len(header["bones"]) < 2:
            return self.add(part["name"], mesh, index, parent)

        names = [bone["name"] for bone in header["bones"]]
        if rig and not part["bone"] and self.fits(rig, header, lod):
            # 옷은 몸과 같은 뼈로 움직인다.
            self.rigs[index] = rig
            obj = self.add(part["name"], mesh, index, parent)
            add_skin(obj, lod, rig, names)
            return obj

        rig, names = build_armature(
            f"{part['name']}_Armature", header["bones"], self.collection)
        self.place(rig, index, parent)
        self.rigs[index] = rig
        self.armatures.append(rig)
        obj = bpy.data.objects.new(part["name"], mesh)
        self.collection.objects.link(obj)
        obj.parent = rig
        add_skin(obj, lod, rig, names)
        return rig

    @staticmethod
    def fits(rig, header, lod):
        """모델이 쓰는 뼈가 armature에도 있고 자리가 대체로 같은지 확인한다.

        표정 뼈의 자리는 얼굴마다 조금씩 달라서 중앙값으로 본다.
        """
        worlds = []
        for bone in header["bones"]:
            matrix = Matrix.LocRotScale(
                bone["translation"], bone_rotation(bone), None)
            if bone["parent"] >= 0:
                matrix = worlds[bone["parent"]] @ matrix
            worlds.append(matrix)
        distances = []
        for i in np.unique(lod["skin_bones"][lod["skin_weights"] > 0]):
            own = rig.data.bones.get(header["bones"][i]["name"])
            if own is None:
                return False
            distances.append(
                (own.head_local - worlds[i].translation).length)
        return np.median(distances) < REST_TOLERANCE

    def add(self, name, data, index, parent):
        obj = bpy.data.objects.new(name, data)
        self.collection.objects.link(obj)
        if data is None:
            obj.empty_display_size = 0.1
        self.place(obj, index, parent)
        return obj

    def place(self, obj, index, parent):
        """부품을 부모 물체나 부모 뼈에 붙인다."""
        obj.matrix_basis = self.worlds[index]
        if parent >= 0:
            obj.parent = self.anchors[parent]
            obj.matrix_basis = (
                self.worlds[parent].inverted() @ self.worlds[index])
            rig = self.rigs.get(parent)
            bone = rig and rig.data.bones.get(self.parts[index]["bone"])
            if bone:
                obj.parent = rig
                obj.parent_type = "BONE"
                obj.parent_bone = bone.name
                # Blender는 뼈의 끝을 자식의 원점으로 쓴다.
                obj.matrix_basis = (
                    Matrix.Translation((0, -bone.length, 0))
                    @ object_matrix(self.parts[index]["local"]))


def main():
    manifest_path, output = sys.argv[sys.argv.index("--") + 1:]
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    bpy.ops.wm.read_homefile(use_empty=True)
    collection = new_collection(manifest["name"])
    collection["enfusion_source"] = manifest["source"]
    materials = {path: MaterialBuilder(entry).build()
                 for path, entry in manifest["materials"].items()}
    library = ModelLibrary(manifest["packages"], materials)
    armatures = PrefabBuilder(manifest, library, collection).build()
    clips, warnings = add_clips(manifest["clips"], armatures)
    show_materials()
    bpy.ops.wm.save_as_mainfile(filepath=output, check_existing=False)
    print("\nENBL_RESULT:" + json.dumps({
        "parts": len(manifest["parts"]), "meshes": len(library.meshes),
        "bones": sum(len(a.data.bones) for a in armatures),
        "materials": [m.name for m in materials.values()],
        "images": [i.name for i in bpy.data.images if i.packed_file],
        "clips": clips, "warnings": warnings,
    }), flush=True)


if __name__ == "__main__":
    main()
