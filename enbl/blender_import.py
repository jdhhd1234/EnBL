"""Blender 내부에서 .xob 모델을 조립하는 스크립트. enbl.blender가 호출한다."""

import functools
import json
import re
import struct
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enbl.blender_anim import add_clips  # noqa: E402
from enbl.blender_layers import LayerMixer, uv_mapping  # noqa: E402

# 텍스처 이름의 접미사가 채널 배치를 정한다 (Bohemia "Textures" 문서).
COLOR_SUFFIXES = {"BC", "BCA", "BCR", "MCR"}
NORMAL_SUFFIXES = {"N", "NMO", "NTC", "NHO"}
LAYERED_CLASSES = {"MatPBRMulti", "MatPBR2Layers"}
# DXGI의 sRGB 형식 번호: RGBA8, BC1, BC2, BC3, BGRA8, BC7
SRGB_FORMATS = {29, 72, 75, 78, 91, 99}


def read_lods(data, header):
    """core/src/enfusion/xob_package.cpp가 쓴 순서대로 배열을 읽는다."""
    offset = 0

    def take(count, width, kind="<f4"):
        nonlocal offset
        array = np.frombuffer(data, kind, count * width, offset)
        offset += array.nbytes
        return array.reshape(count, width)

    for lod in header["lods"]:
        vertices, triangles = lod["vertices"], lod["triangles"]
        lod["indices"] = take(triangles, 3, "<u4")
        lod["triangle_materials"] = take(triangles, 1, "<u4")
        lod["positions"] = take(vertices, 3)
        lod["normals"] = take(vertices, 3)
        lod["uvs"] = [take(vertices, 2) for _ in range(lod["uv_sets"])]
        if lod["colors"]:
            lod["color_values"] = take(vertices, 4, "u1")
        if lod["skinned"]:
            lod["skin_bones"] = take(vertices, 4, "<u4")
            lod["skin_weights"] = take(vertices, 4)
        lod["morph_values"] = [
            (morph, take(count, 1, "<u4")[:, 0], take(count, 3))
            for morph, count in lod["morphs"]
        ]
    if offset != len(data):
        raise RuntimeError("model data size mismatch")
    return header["lods"]


def number(material, key, default):
    values = material["values"].get(key)
    return float(values[0]) if values else default


def color(material, key):
    values = [float(v) for v in material["values"].get(key, [])[:3]]
    return (*values, 1.0) if len(values) == 3 else None


class MaterialBuilder:
    """머티리얼 하나를 Principled BSDF로 근사한다."""

    def __init__(self, entry, pack=True):
        self.entry = entry
        self.pack = pack
        self.material = bpy.data.materials.new(entry["name"])
        self.material.use_nodes = True
        self.material["enfusion_material"] = entry["path"]
        self.material["enfusion_class"] = entry["class"]
        self.tree = self.material.node_tree
        self.shader = next(
            n for n in self.tree.nodes if n.type == "BSDF_PRINCIPLED")
        self.transmittance = None

    def link(self, source, target):
        self.tree.links.new(source, target)

    def math(self, operation, first, second):
        node = self.tree.nodes.new("ShaderNodeMath")
        node.operation = operation
        self.link(first, node.inputs[0])
        node.inputs[1].default_value = second
        return node.outputs[0]

    def scaled(self, source, key):
        scale = number(self.entry, key, 1.0)
        if scale == 1.0:
            return source
        result = self.math("MULTIPLY", source, scale)
        result.node.use_clamp = True
        return result

    def split(self, texture):
        node = self.tree.nodes.new("ShaderNodeSeparateColor")
        self.link(texture.outputs["Color"], node.inputs[0])
        return node.outputs

    def build(self):
        if self.entry["class"] in LAYERED_CLASSES:
            LayerMixer(self.tree, self.shader, self.entry,
                       lambda path: load_image(path, self.pack)).build()
            return self.material
        if self.entry["class"] == "MatLightPortal":
            # 실내로 들어오는 빛을 계산하는 면이라 게임에서는 보이지 않는다.
            self.shader.inputs["Alpha"].default_value = 0.0
            return self.material
        used = set()
        tiling = self.make_tiling()
        for row, item in enumerate(self.entry["textures"]):
            texture = self.tree.nodes.new("ShaderNodeTexImage")
            texture.location = (-900, 400 - 300 * row)
            texture.label = item["slot"]
            texture.image = load_image(item["file"], self.pack)
            if tiling and not item["slot"].startswith("Detail"):
                self.link(tiling, texture.inputs["Vector"])
            role = self.find_role(item)
            # 역할이 겹치는 텍스처는 첫 번째만 연결하고 나머지는 노드로 남긴다.
            if role and role not in used:
                used.add(role)
                getattr(self, f"connect_{role}")(texture)
        self.apply_values(used)
        if self.transmittance:
            self.add_translucency()
        return self.material

    def make_tiling(self):
        """텍스처 반복 배율이 있는 머티리얼의 UV를 만든다."""
        transform = self.entry["values"].get("GlobalMapsUVTransform")
        if not transform or len(transform) != 5:
            return None
        return uv_mapping(self.tree, transform, "UVMap_0")

    def is_blended(self):
        return self.entry["values"].get("BlendMode") == ["AlphaBlend"]

    def is_opaque(self):
        """OpacityMap이 있어도 투명하지 않은 머티리얼인지 확인한다.

        얼굴과 모자의 OpacityMap은 카메라가 가까울 때만 쓰는 점무늬다.
        """
        values = self.entry["values"]
        return (self.entry["class"] in ("MatPBRBasic", "MatPBRSkinProfile")
                and "AlphaTest" not in values
                and values.get("BlendMode", ["None"]) == ["None"])

    def find_role(self, item):
        if item["slot"] == "OpacityMap":
            return None if self.is_opaque() else "opacity"
        if item["slot"].startswith("Emissive"):
            return "emission"
        suffix = image_suffix(item["file"])
        if suffix in COLOR_SUFFIXES:
            return "color"
        if suffix in NORMAL_SUFFIXES:
            return "normal"
        return None

    def connect_color(self, texture):
        suffix = image_suffix(texture.image.name)
        source = texture.outputs["Color"]
        tint = color(self.entry, "Color")
        if tint and tint != (1.0, 1.0, 1.0, 1.0):
            mix = self.tree.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            sockets = [s for s in mix.inputs if s.type == "RGBA"]
            self.link(source, sockets[0])
            sockets[1].default_value = tint
            source = next(s for s in mix.outputs if s.type == "RGBA")
        self.link(source, self.shader.inputs["Base Color"])
        if suffix in ("BCR", "MCR"):
            self.link(self.scaled(texture.outputs["Alpha"], "RoughnessScale"),
                      self.shader.inputs["Roughness"])
        elif suffix == "BCA":
            self.link(texture.outputs["Alpha"], self.shader.inputs["Alpha"])

    def connect_normal(self, texture):
        channels = self.split(texture)
        # Enfusion은 DirectX 노멀이라 G를 뒤집고, 저장하지 않는 Z는 계산한다.
        combine = self.tree.nodes.new("ShaderNodeCombineColor")
        self.link(channels["Red"], combine.inputs["Red"])
        green = self.math("MULTIPLY_ADD", channels["Green"], -1.0)
        green.node.inputs[2].default_value = 1.0
        self.link(green, combine.inputs["Green"])
        self.link(self.normal_z(channels), combine.inputs["Blue"])

        normal = self.tree.nodes.new("ShaderNodeNormalMap")
        normal.inputs["Strength"].default_value = number(
            self.entry, "NormalPower", 1.0)
        self.link(combine.outputs[0], normal.inputs["Color"])
        self.link(normal.outputs["Normal"], self.shader.inputs["Normal"])
        suffix = image_suffix(texture.image.name)
        if suffix == "NTC":
            self.transmittance = channels["Blue"]
        # 나무줄기 셰이더는 NMO의 metalness를 무시한다 (Bohemia 문서).
        elif suffix == "NMO" and self.entry["class"] != "MatPBRTreeTrunk":
            self.link(self.scaled(channels["Blue"], "MetalnessScale"),
                      self.shader.inputs["Metallic"])

    def normal_z(self, channels):
        combine = self.tree.nodes.new("ShaderNodeCombineXYZ")
        for index, name in enumerate(("Red", "Green")):
            value = self.math("MULTIPLY_ADD", channels[name], 2.0)
            value.node.inputs[2].default_value = -1.0
            self.link(value, combine.inputs[index])
        dot = self.tree.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        self.link(combine.outputs[0], dot.inputs[0])
        self.link(combine.outputs[0], dot.inputs[1])
        rest = self.math("MULTIPLY_ADD", dot.outputs["Value"], -1.0)
        rest.node.inputs[2].default_value = 1.0
        rest.node.use_clamp = True
        z = self.math("POWER", rest, 0.5)
        result = self.math("MULTIPLY_ADD", z, 0.5)
        result.node.inputs[2].default_value = 0.5
        return result

    def connect_opacity(self, texture):
        alpha = self.split(texture)["Red"]
        if self.is_cutout():
            alpha = self.math("GREATER_THAN", alpha,
                              number(self.entry, "AlphaTest", 0.5))
        elif self.is_blended():
            alpha = self.scaled(alpha, "AlphaMul")
        self.link(alpha, self.shader.inputs["Alpha"])

    def is_cutout(self):
        """잎처럼 반투명 없이 잘라내는 머티리얼인지 확인한다."""
        # 도로 가장자리는 땅과 부드럽게 섞인다.
        if ("Glass" in self.entry["class"] or "Road" in self.entry["class"]
                or self.is_blended()):
            return False
        return ("Tree" in self.entry["class"]
                or "AlphaTest" in self.entry["values"])

    def add_translucency(self):
        """잎을 통과하는 빛을 더한다. 없으면 그늘진 잎이 너무 어둡다."""
        nodes = self.tree.nodes
        output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
        leaf = nodes.new("ShaderNodeBsdfTranslucent")
        base = self.shader.inputs["Base Color"]
        if base.is_linked:
            self.link(base.links[0].from_socket, leaf.inputs["Color"])
        light = nodes.new("ShaderNodeMixShader")
        # 투과율이 1이어도 절반은 표면에서 반사되는 것으로 본다.
        self.link(self.math("MULTIPLY", self.transmittance, 0.5),
                  light.inputs[0])
        self.link(self.shader.outputs[0], light.inputs[1])
        self.link(leaf.outputs[0], light.inputs[2])

        # 투과광에도 같은 투명도를 적용해야 잎 카드의 빈 곳이 보이지 않는다.
        cut = nodes.new("ShaderNodeMixShader")
        cut.inputs[0].default_value = 1.0
        alpha = self.shader.inputs["Alpha"]
        if alpha.is_linked:
            self.link(alpha.links[0].from_socket, cut.inputs[0])
            self.tree.links.remove(alpha.links[0])
        self.link(nodes.new("ShaderNodeBsdfTransparent").outputs[0],
                  cut.inputs[1])
        self.link(light.outputs[0], cut.inputs[2])
        self.link(cut.outputs[0], output.inputs["Surface"])

    def connect_emission(self, texture):
        self.link(texture.outputs["Color"],
                  self.shader.inputs["Emission Color"])
        self.shader.inputs["Emission Strength"].default_value = 1.0

    def apply_values(self, used):
        tint = color(self.entry, "Color")
        if tint and "color" not in used:
            self.shader.inputs["Base Color"].default_value = tint
        if self.is_blended() and not self.shader.inputs["Alpha"].is_linked:
            self.shader.inputs["Alpha"].default_value = min(
                number(self.entry, "AlphaMul", 1.0), 1.0)
        if "Glass" in self.entry["class"]:
            self.shader.inputs["Transmission Weight"].default_value = 1.0


def image_suffix(name):
    stem = re.sub(r"(\.(dds|png))?(\.\d+)?$", "", name, flags=re.IGNORECASE)
    return stem.rpartition("_")[2].upper()


def is_srgb(path):
    """DDS 헤더의 형식을 따르고, 적혀 있지 않으면 이름으로 정한다."""
    with open(path, "rb") as file:
        header = file.read(132)
    if header[84:88] == b"DX10":
        return struct.unpack_from("<I", header, 128)[0] in SRGB_FORMATS
    return image_suffix(Path(path).name) in COLOR_SUFFIXES | {"EM"}


@functools.cache
def load_image(path, pack=True):
    image = bpy.data.images.load(path, check_existing=True)
    if not image.packed_file:
        if image.size[0] == 0:
            raise RuntimeError(f"Blender cannot read texture: {path}")
        # alpha는 투명도가 아니라 roughness나 AO라서 색과 섞이면 안 된다.
        image.alpha_mode = "CHANNEL_PACKED"
        if is_srgb(path):
            image.colorspace_settings.name = "sRGB"
        else:
            image.colorspace_settings.name = "Non-Color"
        if pack:
            image.pack()
        else:
            image["enbl_ready"] = True
    return image


def bone_rotation(bone):
    x, y, z, w = bone["rotation"]
    return Quaternion((w, x, y, z))


def build_armature(name, bones, collection):
    armature = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, armature)
    collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")

    world = {}

    def world_matrix(index):
        if index not in world:
            bone = bones[index]
            matrix = Matrix.LocRotScale(
                bone["translation"], bone_rotation(bone), None)
            if bone["parent"] >= 0:
                matrix = world_matrix(bone["parent"]) @ matrix
            world[index] = matrix
        return world[index]

    created = [armature.edit_bones.new(bone["name"]) for bone in bones]
    for index, bone in enumerate(bones):
        distances = [
            Vector(child["translation"]).length for child in bones
            if child["parent"] == index
        ]
        # Blender는 길이가 0인 뼈를 지우므로 최소 길이를 둔다.
        length = max([d for d in distances if d > 0.001], default=0.05)
        created[index].head = (0, 0, 0)
        created[index].tail = (0, length, 0)
        created[index].matrix = world_matrix(index)
        if bone["parent"] >= 0:
            created[index].parent = created[bone["parent"]]
    names = [bone.name for bone in created]
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj, names


def healthy_triangles(lod, materials):
    """캐릭터가 다쳤을 때만 보이는 면을 뺀 삼각형을 고른다.

    멀쩡한 면과 똑같은 자리에 겹쳐 있어서 투명하게 만들어도 그림이 깨진다.
    """
    paths = [m["enfusion_material"] if m else "" for m in materials]
    wounds = {i for i, path in enumerate(paths)
              if "Assets/Characters/" in path and "_wound" in path.lower()}
    if wounds:
        # 눈썹처럼 머티리얼이 같은 면도 부상용으로 한 벌 더 있다.
        wounds |= {i for i, path in enumerate(paths) if path in paths[:i]}
    return ~np.isin(lod["triangle_materials"].ravel(), list(wounds))


def build_mesh_data(name, lod, materials):
    mesh = bpy.data.meshes.new(name)
    # 같은 정점을 두 번 쓰는 삼각형은 넓이가 없고, 노멀을 넣을 때 Blender가 죽는다.
    indices = lod["indices"]
    valid = (indices != np.roll(indices, 1, axis=1)).all(axis=1)
    valid &= healthy_triangles(lod, materials)
    indices = indices[valid]
    mesh.from_pydata(lod["positions"].tolist(), [], indices.tolist())
    for material in materials:
        mesh.materials.append(material)
    mesh.polygons.foreach_set(
        "material_index",
        lod["triangle_materials"][valid].ravel().astype("i4"))

    corners = indices.ravel()
    for index, uvs in enumerate(lod["uvs"]):
        layer = mesh.uv_layers.new(name=f"UVMap_{index}")
        layer.data.foreach_set("uv", uvs[corners].ravel())
    if lod["colors"]:
        attribute = mesh.color_attributes.new("Color", "BYTE_COLOR", "POINT")
        attribute.data.foreach_set(
            "color_srgb", (lod["color_values"] / 255.0).astype("f4").ravel())
    mesh.normals_split_custom_set_from_vertices(lod["normals"].tolist())
    return mesh


def build_mesh(name, lod, materials, header):
    mesh = build_mesh_data(name, lod, materials)
    obj = bpy.data.objects.new(name, mesh)
    if lod["morph_values"]:
        obj.shape_key_add(name="Basis", from_mix=False)
        for morph, vertices, offsets in lod["morph_values"]:
            morph_name = header["morphs"][morph]
            key = (mesh.shape_keys.key_blocks.get(morph_name)
                   or obj.shape_key_add(name=morph_name, from_mix=False))
            points = lod["positions"].copy()
            key.data.foreach_get("co", points.reshape(-1))
            points[vertices] += offsets
            key.data.foreach_set("co", points.reshape(-1))
    return obj


def add_skin(obj, lod, armature, bone_names):
    bones, weights = lod["skin_bones"], lod["skin_weights"]
    for bone in np.unique(bones[weights > 0]):
        group = obj.vertex_groups.new(name=bone_names[bone])
        for slot in range(4):
            chosen = (bones[:, slot] == bone) & (weights[:, slot] > 0)
            values = weights[chosen, slot]
            for weight in np.unique(values):
                vertices = np.flatnonzero(chosen)[values == weight]
                group.add(vertices.tolist(), float(weight), "ADD")
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = armature


def show_materials():
    """기본값인 Solid 모드에서는 텍스처가 보이지 않아 보기 방식을 바꾼다."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.shading.type = "MATERIAL"


def main():
    manifest_path, output = sys.argv[sys.argv.index("--") + 1:]
    with open(manifest_path, encoding="utf-8") as file:
        manifest = json.load(file)
    with open(manifest["model"], "rb") as file:
        header = json.loads(file.readline())
        lods = read_lods(file.read(), header)

    bpy.ops.wm.read_homefile(use_empty=True)
    name = manifest["name"]
    collection = bpy.data.collections.new(name)
    collection["enfusion_source"] = manifest["source"]
    bpy.context.scene.collection.children.link(collection)

    materials = [MaterialBuilder(m).build() for m in manifest["materials"]]
    armature, bone_names = None, []
    if header["bones"]:
        armature, bone_names = build_armature(
            f"{name}_Armature", header["bones"], collection)

    rows = []
    for index, lod in enumerate(lods):
        obj = build_mesh(f"{name}_LOD{index}", lod, materials, header)
        collection.objects.link(obj)
        if armature:
            obj.parent = armature
        if lod["skinned"]:
            add_skin(obj, lod, armature, bone_names)
        obj["enfusion_lod_factor"] = lod["factor"]
        # 겹쳐 보이지 않게 가장 자세한 LOD만 보여준다.
        obj.hide_viewport = obj.hide_render = index > 0
        rows.append({"name": obj.name, "vertices": lod["vertices"],
                     "triangles": lod["triangles"]})

    clips, warnings = add_clips(
        manifest["clips"], [armature] if armature else [])
    show_materials()
    bpy.ops.wm.save_as_mainfile(filepath=output, check_existing=False)
    print("\nENBL_RESULT:" + json.dumps({
        "lods": rows, "bones": bone_names, "morphs": header["morphs"],
        "materials": [m.name for m in materials],
        "images": [i.name for i in bpy.data.images if i.packed_file],
        "clips": clips, "warnings": warnings,
    }), flush=True)


if __name__ == "__main__":
    main()
