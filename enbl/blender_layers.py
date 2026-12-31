"""여러 겹 머티리얼(MatPBRMulti, MatPBR2Layers)을 Blender 노드로 만든다.

섞는 식은 Bohemia의 Enfusion Blender Tools가 쓰는 것과 같다.
"""

import math

import bpy

UV_MAPS = {"UV set 2": "UVMap_1", "UV set 3": "UVMap_2"}
NEUTRAL = (0.5, 0.5, 0.5)


def make_node(tree, kind, *sources, **settings):
    """노드를 만들고 sources를 입력에 순서대로 연결하거나 값으로 넣는다."""
    node = tree.nodes.new(kind)
    for key, value in settings.items():
        setattr(node, key, value)
    for socket, source in zip(node.inputs, sources):
        if isinstance(source, bpy.types.NodeSocket):
            tree.links.new(source, socket)
        elif source is not None:
            socket.default_value = source
    return node


def uv_mapping(tree, transform, uv_map):
    """MatUVTransform을 적용한 UV. Blender의 V는 1 - v라서 오프셋을 보정한다."""
    tile_u, tile_v, offset_u, offset_v, degrees = transform
    angle = math.radians(degrees)
    x, y = offset_u, -offset_v - tile_v
    location = (x * math.cos(angle) - y * math.sin(angle),
                x * math.sin(angle) + y * math.cos(angle), 0)
    source = make_node(tree, "ShaderNodeUVMap", uv_map=uv_map)
    return make_node(tree, "ShaderNodeMapping", source.outputs[0], location,
                     (0, 0, angle), (tile_u, tile_v, 1)).outputs[0]


class LayerMixer:
    """머티리얼의 층을 아래에서 위로 섞어 Principled BSDF에 연결한다.

    shortcut: CombineMode(overlay 층)와 AO는 무시한다. 쓰는 에셋이 나오면 추가.
    """

    def __init__(self, tree, shader, entry, load):
        self.tree = tree
        self.shader = shader
        self.values = entry["values"]
        self.files = {t["slot"]: t["file"] for t in entry["textures"]}
        self.load = load
        self.uvs = {}

    def number(self, key, default):
        values = self.values.get(key)
        return float(values[0]) if values else default

    def color(self, key):
        return tuple(float(v) for v in self.values.get(key, (1, 1, 1))[:3])

    def math(self, operation, *sources, clamp=False):
        return make_node(self.tree, "ShaderNodeMath", *sources,
                         operation=operation, use_clamp=clamp).outputs[0]

    def vector(self, operation, *sources):
        return make_node(self.tree, "ShaderNodeVectorMath", *sources,
                         operation=operation).outputs[0]

    def mix(self, factor, first, second, blend=None):
        """blend가 없으면 숫자를, 있으면 색을 섞는다."""
        kind, socket_type = "FLOAT", "VALUE"
        if blend:
            kind, socket_type = "RGBA", "RGBA"
        node = make_node(self.tree, "ShaderNodeMix", data_type=kind)
        if blend:
            node.blend_type = blend
        inputs = [s for s in node.inputs
                  if s.enabled and s.type == socket_type]
        if blend:
            inputs.insert(0, next(s for s in node.inputs if s.enabled))
        for socket, source in zip(inputs, (factor, first, second)):
            if isinstance(source, bpy.types.NodeSocket):
                self.tree.links.new(source, socket)
            elif isinstance(source, tuple):
                socket.default_value = (*source, 1)
            else:
                socket.default_value = source
        return next(s for s in node.outputs if s.enabled)

    def uv(self, source_key, *transform_keys):
        """같은 UV를 쓰는 텍스처끼리 노드를 함께 쓴다."""
        uv_map = UV_MAPS.get(
            " ".join(self.values.get(source_key, [])), "UVMap_0")
        transform = next((tuple(self.values[k]) for k in transform_keys
                          if k in self.values), (1, 1, 0, 0, 0))
        key = uv_map, transform
        if key not in self.uvs:
            self.uvs[key] = uv_mapping(self.tree, transform, uv_map)
        return self.uvs[key]

    def image(self, slot, uv):
        """텍스처의 색과 alpha 출력. 텍스처가 없으면 None 두 개."""
        if slot not in self.files:
            return None, None
        node = make_node(self.tree, "ShaderNodeTexImage", uv,
                         image=self.load(self.files[slot]), label=slot)
        return node.outputs["Color"], node.outputs["Alpha"]

    def split(self, color):
        return make_node(
            self.tree, "ShaderNodeSeparateColor", color).outputs

    def scaled(self, source, scale):
        if source is None:
            return min(scale, 1.0)
        return self.math("MULTIPLY", source, scale, clamp=True)

    def normal(self, texture, strength):
        """DirectX 노멀의 기울기만 -1~1로 꺼낸다. Z는 나중에 더한다."""
        return self.vector(
            "MULTIPLY_ADD", texture, (2 * strength, -2 * strength, 0),
            (-strength, strength, 0))

    def mask(self, amount, detail, sharpness, offset):
        """큰 마스크 경계를 세부 마스크 무늬로 흐트러뜨린다."""
        if offset:
            amount = self.math("ADD", amount, offset, clamp=True)
        if not sharpness:
            return amount
        base = self.math("MULTIPLY_ADD", amount, 1 + sharpness, -sharpness)
        if detail is None:
            return self.math("MAXIMUM", base, 0.0)
        return self.math("MULTIPLY_ADD", self.split(detail)[0], sharpness,
                         base, clamp=True)

    def layer(self, color, bcr, nmo, scales, uv):
        """층 하나의 색, roughness, metalness, 노멀 기울기."""
        roughness, metalness, strength = scales
        texture, alpha = self.image(bcr, uv)
        tint = self.color(color)
        if texture:
            tint = self.vector("MULTIPLY", texture, tint)
        normal_map, _ = self.image(nmo, uv)
        metal, slope = 0.0, (0.0, 0.0, 0.0)
        if normal_map:
            metal = self.scaled(self.split(normal_map)[2], metalness)
            slope = self.normal(normal_map, strength)
        return tint, self.scaled(alpha, roughness), metal, slope

    def blend(self, factor, below, above):
        color = self.mix(factor, below[0], above[0], "MIX")
        roughness = self.mix(factor, below[1], above[1])
        metal = self.mix(factor, below[2], above[2])
        difference = self.vector("SUBTRACT", above[3], below[3])
        scaled = make_node(self.tree, "ShaderNodeVectorMath", difference,
                           operation="SCALE")
        self.tree.links.new(factor, scaled.inputs["Scale"])
        slope = self.vector("ADD", below[3], scaled.outputs[0])
        return color, roughness, metal, slope

    def overlay(self, result, slot):
        """모델 전체에 걸친 색 변화를 덧씌운다."""
        uv = self.uv("UVSrcGlobalMaps", "GlobalMapsUVTransform")
        texture, alpha = self.image(slot, uv)
        if texture is None:
            return result
        white = self.number("OverlayWhitePower", 1.0)
        black = self.number("OverlayBlackPower", 1.0)
        offset = self.vector("SUBTRACT", texture, NEUTRAL)
        # 밝은 쪽과 어두운 쪽의 세기가 다르다.
        light = self.vector("MAXIMUM", offset, (0, 0, 0))
        dark = self.vector("MINIMUM", offset, (0, 0, 0))
        amount = self.vector("MULTIPLY_ADD", light, (white,) * 3, NEUTRAL)
        amount = self.vector("MULTIPLY_ADD", dark, (black,) * 3, amount)
        color = self.mix(1.0, amount, result[0], "OVERLAY")
        roughness = result[1]
        if slot == "GlobalMCRMap":
            grey = make_node(self.tree, "ShaderNodeCombineXYZ",
                             roughness, roughness, roughness).outputs[0]
            base = make_node(self.tree, "ShaderNodeCombineXYZ",
                             alpha, alpha, alpha).outputs[0]
            roughness = self.split(
                self.mix(1.0, base, grey, "OVERLAY"))[0]
        return color, roughness, *result[2:]

    def build(self):
        if self.two_layers():
            result = self.build_two()
        else:
            result = self.build_multi()
        color, roughness, metal, slope = result
        roughness = self.scaled_value(roughness, "RoughnessScale")
        metal = self.scaled_value(metal, "MetalnessScale")
        for name, value in (("Base Color", color), ("Roughness", roughness),
                            ("Metallic", metal)):
            socket = self.shader.inputs[name]
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            elif isinstance(value, tuple):
                socket.default_value = (*value, 1)
            else:
                socket.default_value = value
        self.tree.links.new(self.final_normal(slope),
                            self.shader.inputs["Normal"])

    def scaled_value(self, value, key):
        scale = self.number(key, 1.0)
        if scale == 1.0 or self.two_layers():
            return value
        return self.math("MULTIPLY", value, scale, clamp=True)

    def two_layers(self):
        return "BCRMap2" in self.files or "Color2" in self.values

    def to_normal(self, slope, uv_map):
        encoded = self.vector("MULTIPLY_ADD", slope, NEUTRAL, (0.5, 0.5, 1))
        node = make_node(self.tree, "ShaderNodeNormalMap", uv_map=uv_map)
        self.tree.links.new(encoded, node.inputs["Color"])
        return node.outputs[0]

    def final_normal(self, slope):
        detail = self.to_normal(slope, "UVMap_0")
        if self.two_layers() or "GlobalNMOMap" not in self.files:
            return detail
        uv = self.uv("UVSrcGlobNormal", "GlobalNMOUVTransform")
        texture, _ = self.image("GlobalNMOMap", uv)
        uv_map = UV_MAPS.get(
            " ".join(self.values.get("UVSrcGlobNormal", [])), "UVMap_0")
        whole = self.to_normal(
            self.normal(texture, self.number("NormalPower", 1.0)), uv_map)
        surface = make_node(self.tree, "ShaderNodeNewGeometry")
        added = self.vector("ADD", detail, whole)
        return self.vector("NORMALIZE", self.vector(
            "SUBTRACT", added, surface.outputs["Normal"]))

    def build_multi(self):
        def scales(number_):
            return [self.number(f"{key}_{number_}", 1.0)
                    for key in ("Roughness", "Metalness", "DetNormal")]

        result = self.layer("Color_1", "BCR_1", "NMO_1", scales(1),
                            self.uv("UVSrcDetail", "UVTransform_1"))
        whole = self.uv("UVSrcGlobalMaps", "GlobalMapsUVTransform")
        texture, _ = self.image("MaskMap", whole)
        channels = self.split(texture) if texture else None
        for number_, name in ((2, "Red"), (3, "Green"), (4, "Blue")):
            if channels is None or not self.number(f"Enabled_{number_}", 0):
                continue
            uv = self.uv("UVSrcDetail", f"UVTransform_{number_}")
            above = self.layer(f"Color_{number_}", f"BCR_{number_}",
                               f"NMO_{number_}", scales(number_), uv)
            amount = self.scaled(channels[name],
                                 self.number(f"Mask{name}Scale", 1.0))
            factor = self.mask(
                amount, self.detail_mask(number_, uv),
                self.number(f"MaskSharpness_{number_}", 0.0),
                self.number(f"MaskOffset_{number_}", 0.0))
            result = self.blend(factor, result, above)

        tint = self.color("Color")
        result = self.overlay(result, "GlobalMCRMap")
        if tint != (1, 1, 1):
            result = (self.vector("MULTIPLY", result[0], tint), *result[1:])
        return self.weather(result, whole)

    def detail_mask(self, number_, uv):
        scale = self.number(f"MaskUVScale_{number_}", 1.0)
        if scale != 1.0:
            uv = self.vector("MULTIPLY", uv, (scale, scale, 0))
        return self.image(f"Mask_{number_}", uv)[0]

    def weather(self, result, whole):
        """VFXMap의 R에는 먼지를, G에는 진흙을 덮는다."""
        texture, _ = self.image("VFXMap", whole)
        if texture is None:
            return result
        places = self.split(texture)
        opacity = self.number("DirtOpacity", 0.0)
        if opacity > 0:
            uv = self.uv("UVSrcDetail", "DirtUVTransform")
            sharpness = self.number("DirtLayerSharpness", 0.0)
            factor = self.math(
                "MULTIPLY_ADD", places[0], 1 + sharpness, -sharpness)
            detail, _ = self.image("DirtMaskMap", uv)
            if detail:
                factor = self.math("MULTIPLY_ADD", self.split(detail)[0],
                                   sharpness, factor)
            factor = self.math("MULTIPLY", factor, opacity, clamp=True)
            above = self.layer(
                "DirtColor", "DirtBCRMap", "",
                [self.number("DirtRoughness", 1.0), 0.0, 0.0], uv)
            result = self.blend(factor, result, (*above[:3], result[3]))
        opacity = self.number("MudOpacity", 0.0)
        if opacity > 0:
            uv = self.uv("UVSrcDetail", "MudUVTransform")
            detail, _ = self.image("MudMaskMap", uv)
            if detail:
                amount = self.math(
                    "MULTIPLY", places[1], self.split(detail)[0])
                factor = self.math("MULTIPLY_ADD", amount, 1 / 0.078,
                                   (opacity - 1) / 0.078, clamp=True)
                above = self.layer(
                    "MudColor", "MudBCRMap", "MudNMOMap",
                    [self.number(key, 1.0) for key in
                     ("MudRoughness", "MudMetalness", "MudDetNormal")], uv)
                result = self.blend(factor, result, above)
        return result

    def build_two(self):
        first = self.layer(
            "Color", "BCRMap", "NMOMap",
            [self.number(key, 1.0) for key in
             ("RoughnessScale", "MetalnessScale", "NormalPower")],
            self.uv("UVSrcMaps", "GlobalMapsUVTransform"))
        second = self.layer(
            "Color2", "BCRMap2", "NMOMap2",
            [self.number(key, 1.0) for key in
             ("RoughnessScale2", "MetalnessScale2", "NormalPower2")],
            self.uv("UVSrcMaps2", "BCRMap2UVTransform"))
        texture, _ = self.image(
            "MaskMap", self.uv("UVSrcMaskMap", "MaskMapUVTransform"))
        if texture is None:
            return self.overlay(first, "GlobalMCMap")
        amount = self.scaled(self.split(texture)[0],
                             self.number("MaskScale", 1.0))
        return self.overlay(self.blend(amount, first, second), "GlobalMCMap")
