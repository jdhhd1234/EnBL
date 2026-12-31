"""Blender 내부에서 맵 구역을 조립하는 스크립트. enbl.blender가 호출한다.

좌표는 구역 중심이 원점이고, 높이는 맵의 높이 그대로다.
"""

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import interpolate_bezier

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enbl.blender_import import (  # noqa: E402
    MaterialBuilder, build_mesh_data, color, load_image, number, read_lods)
from enbl.blender_layers import make_node  # noqa: E402

ROAD_STEP = 0.5
ROAD_COLUMNS = 9
ROAD_OFFSET = 0.03
BLOCK_CELLS = 32


def new_collection(name):
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    return collection


def add_object(name, data, collection):
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    return obj


def to_blender(point):
    return Vector((point[0], point[2], point[1]))


def object_matrix(values):
    """Enfusion의 축 세 개와 위치를 Blender 행렬로 바꾼다."""
    right, up, forward, position = (
        to_blender(values[i:i + 3]) for i in range(0, 12, 3))
    return Matrix((
        (right.x, forward.x, up.x, position.x),
        (right.y, forward.y, up.y, position.y),
        (right.z, forward.z, up.z, position.z),
        (0, 0, 0, 1)))


class Terrain:
    """지형 높이와 표면 재질."""

    def __init__(self, record, center):
        self.record = record
        self.cell = record["cell"]
        self.heights = np.array(record["heights"], "f4")
        self.painter = None
        self.origin = np.array([
            record["min"][i] + record["start"][i] * self.cell - center[i]
            for i in range(2)])

    def height(self, x, y):
        """메시의 삼각형 위의 높이. 도로가 땅에 묻히지 않게 정확히 맞춘다."""
        rows, columns = self.heights.shape
        x = np.clip((x - self.origin[0]) / self.cell, 0, columns - 1.001)
        y = np.clip((y - self.origin[1]) / self.cell, 0, rows - 1.001)
        column, row = x.astype(int), y.astype(int)
        u, v = x - column, y - row
        h00 = self.heights[row, column]
        h10 = self.heights[row, column + 1]
        h01 = self.heights[row + 1, column]
        h11 = self.heights[row + 1, column + 1]
        return np.where(
            u >= v, h00 + u * (h10 - h00) + v * (h11 - h10),
            h00 + v * (h01 - h00) + u * (h11 - h01))

    def contains(self, x, y):
        rows, columns = self.heights.shape
        x = (x - self.origin[0]) / self.cell
        y = (y - self.origin[1]) / self.cell
        return (x >= 0) & (y >= 0) & (x <= columns - 1) & (y <= rows - 1)

    def build(self, materials, collection):
        rows, columns = self.heights.shape
        x, y = np.meshgrid(np.arange(columns), np.arange(rows))
        vertices = np.stack([
            x * self.cell + self.origin[0], y * self.cell + self.origin[1],
            self.heights], -1).reshape(-1, 3)
        corner = (y[:-1, :-1] * columns + x[:-1, :-1]).ravel()
        faces = np.stack([
            corner, corner + 1, corner + columns + 1,
            corner, corner + columns + 1, corner + columns],
            -1).reshape(-1, 3)
        mesh = bpy.data.meshes.new("Terrain")
        mesh.from_pydata(vertices.tolist(), [], faces.tolist())
        mesh.shade_smooth()

        obj = add_object("Terrain", mesh, collection)
        if self.record["tiles"]:
            self.painter = TerrainPainter(
                self.record, materials, obj, self.origin.tolist())
            self.painter.paint(
                mesh, x[:-1, :-1].ravel(), y[:-1, :-1].ravel())

    def material_at(self, position):
        """땅과 같은 재질을 입는 물체에 쓸, 그 자리의 지형 머티리얼."""
        if self.painter is None:
            return None
        rows, columns = self.heights.shape
        x, y = (np.array(position[:2]) - self.origin) / self.cell
        block = (int(np.clip(x, 0, columns - 2)) // BLOCK_CELLS,
                 int(np.clip(y, 0, rows - 2)) // BLOCK_CELLS)
        return self.painter.blocks[block]


class TerrainPainter:
    """엔진이 1m마다 저장한 표면 재질을 섞어서 칠한다."""

    def __init__(self, record, materials, obj, origin):
        self.record = record
        self.materials = materials
        self.object = obj
        self.origin = origin
        index, self.color = self.assemble()
        self.surfaces = [int(s) for s in np.unique(index)]
        self.weights = np.stack([
            self.blur((index == surface).astype("f4"))
            for surface in self.surfaces], -1)
        self.masks = [self.mask_image(i)
                      for i in range(0, len(self.surfaces), 3)]
        self.color_image = self.new_image("Terrain_Satellite", self.color,
                                          "sRGB")
        self.made = {}
        self.blocks = {}

    def assemble(self):
        """조각을 이어 붙이고 구역만큼 잘라낸다. 행은 y가 커지는 순서다."""
        cells = self.record["tile_cells"]
        index = color = None
        first = [min(t[k] for t in self.record["tiles"]) for k in "xz"]
        size = [max(t[k] for t in self.record["tiles"]) - first[i] + 1
                for i, k in enumerate("xz")]
        for tile in self.record["tiles"]:
            data = Path(tile["materials"]).read_bytes()
            side = int.from_bytes(data[:4], "little")
            texels = np.frombuffer(data, "<u2", side * side, 4)
            if index is None:
                index = np.zeros((size[1] * side, size[0] * side), "u2")
                color = np.full((*index.shape, 3), 0.5, "f4")
            row = (tile["z"] - first[1]) * side
            column = (tile["x"] - first[0]) * side
            place = np.s_[row:row + side, column:column + side]
            index[place] = texels.reshape(side, side)
            if tile["color"]:
                color[place] = self.read_color(tile["color"], side)
        scale = index.shape[1] / (size[0] * cells)
        start = [round((self.record["start"][i] - first[i] * cells) * scale)
                 for i in range(2)]
        end = [start[i] + round((self.record["count"][i] - 1) * scale)
               for i in range(2)]
        area = np.s_[start[1]:end[1], start[0]:end[0]]
        return index[area], color[area]

    @staticmethod
    def read_color(path, side):
        image = bpy.data.images.load(path)
        width, height = image.size
        pixels = np.empty(width * height * 4, "f4")
        image.pixels.foreach_get(pixels)
        bpy.data.images.remove(image)
        # 파일의 첫 행이 z가 가장 작은 곳인데 Blender는 뒤집어 읽는다.
        pixels = pixels.reshape(height, width, 4)[::-1, :, :3]
        rows = np.arange(side) * height // side
        columns = np.arange(side) * width // side
        return pixels[rows][:, columns]

    @staticmethod
    def blur(weight):
        """재질 경계를 약 2m에 걸쳐 부드럽게 한다."""
        for _ in range(2):
            padded = np.pad(weight, 1, mode="edge")
            weight = sum(
                padded[y:y + weight.shape[0], x:x + weight.shape[1]]
                for y in range(3) for x in range(3)) / 9
        return weight

    @staticmethod
    def new_image(name, rgb, color_space):
        height, width = rgb.shape[:2]
        image = bpy.data.images.new(name, width, height)
        image.colorspace_settings.name = color_space
        pixels = np.ones((height, width, 4), "f4")
        pixels[..., :rgb.shape[2]] = rgb
        image.pixels.foreach_set(pixels.ravel())
        image.pack()
        return image

    def mask_image(self, first):
        rgb = np.zeros((*self.weights.shape[:2], 3), "f4")
        chosen = self.weights[..., first:first + 3]
        rgb[..., :chosen.shape[2]] = chosen
        return self.new_image(f"Terrain_Mask{first // 3}", rgb, "Non-Color")

    def paint(self, mesh, x, y):
        """블록마다 실제로 쓰는 재질만 연결해 텍스처 수 제한을 피한다."""
        block_x, block_y = x // BLOCK_CELLS, y // BLOCK_CELLS
        rows, columns = self.weights.shape[:2]
        scale = columns / (self.record["count"][0] - 1)
        slots = np.zeros(len(x), "i4")
        for bx in range(block_x.max() + 1):
            for by in range(block_y.max() + 1):
                area = self.weights[
                    max(int(by * BLOCK_CELLS * scale) - 1, 0):
                    int((by + 1) * BLOCK_CELLS * scale) + 1,
                    max(int(bx * BLOCK_CELLS * scale) - 1, 0):
                    int((bx + 1) * BLOCK_CELLS * scale) + 1]
                used = tuple(np.flatnonzero(area.max((0, 1)) > 0).tolist())
                if used not in self.made:
                    self.made[used] = len(mesh.materials)
                    mesh.materials.append(self.build_material(used))
                slots[(block_x == bx) & (block_y == by)] = self.made[used]
                self.blocks[int(bx), int(by)] = mesh.materials[
                    self.made[used]]
        mesh.polygons.foreach_set("material_index", np.repeat(slots, 2))

    def build_material(self, used):
        material = bpy.data.materials.new(f"Terrain_{len(self.made) - 1}")
        material.use_nodes = True
        builder = SurfaceMixer(material.node_tree, self)
        for number_ in used:
            surface = self.surfaces[number_]
            reference = self.record["materials"][surface]
            builder.add(self.materials[reference], self.masks[number_ // 3],
                        number_ % 3)
        builder.finish()
        return material


class SurfaceMixer:
    """표면 재질을 weight로 더해 Principled BSDF 하나로 만든다."""

    def __init__(self, tree, painter):
        self.tree = tree
        self.shader = next(
            n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        self.masks = {}
        self.totals = {}
        # 지형 오브젝트 기준 위치를 써서 땅 위의 물체에도 무늬가 이어진다.
        place = self.node("ShaderNodeTexCoord", object=painter.object)
        record = painter.record
        cell = record["cell"]
        shift = [record["start"][i] * cell - painter.origin[i]
                 for i in range(2)]
        self.meters = self.node(
            "ShaderNodeVectorMath", place.outputs["Object"], (*shift, 0),
            operation="ADD").outputs[0]
        size = [(count - 1) * cell for count in record["count"]]
        self.region = self.node(
            "ShaderNodeVectorMath", place.outputs["Object"],
            (1 / size[0], 1 / size[1], 0),
            (-painter.origin[0] / size[0], -painter.origin[1] / size[1], 0),
            operation="MULTIPLY_ADD").outputs[0]
        self.satellite = self.image(
            painter.color_image, self.region, "EXTEND").outputs[0]

    def node(self, kind, *sources, **settings):
        return make_node(self.tree, kind, *sources, **settings)

    def image(self, image, vector, extension="REPEAT"):
        return self.node("ShaderNodeTexImage", vector, image=image,
                         extension=extension)

    def add_total(self, name, value, weight):
        scaled = self.node("ShaderNodeVectorMath", value,
                           operation="SCALE")
        self.tree.links.new(weight, scaled.inputs["Scale"])
        result = scaled.outputs[0]
        if name in self.totals:
            result = self.node("ShaderNodeVectorMath", self.totals[name],
                               result, operation="ADD").outputs[0]
        self.totals[name] = result

    def add(self, entry, mask, channel):
        if mask.name not in self.masks:
            self.masks[mask.name] = self.node(
                "ShaderNodeSeparateColor",
                self.image(mask, self.region, "EXTEND").outputs[0])
        weight = self.masks[mask.name].outputs[channel]

        scale = 1 / max(number(entry, "ScaleUV", 4.0), 0.01)
        meters = self.node("ShaderNodeVectorMath", self.meters,
                           (scale, scale, 0), operation="MULTIPLY")
        files = {t["slot"]: t["file"] for t in entry["textures"]}
        if "BCRMap" in files:
            image = load_image(files["BCRMap"], False)
            texture = self.image(image, meters.outputs[0])
            base = self.tint(texture.outputs["Color"], image,
                             number(entry, "SatMapBlend", 0.0))
            shade = color(entry, "Color") or (1, 1, 1, 1)
            base = self.node("ShaderNodeVectorMath", base, shade[:3],
                             operation="MULTIPLY").outputs[0]
            roughness = self.node("ShaderNodeCombineXYZ",
                                  texture.outputs["Alpha"]).outputs[0]
        else:
            base, roughness = self.satellite, (0.9, 0.0, 0.0)
        self.add_total("color", base, weight)
        self.add_total("roughness", roughness, weight)
        normal = (0.5, 0.5, 0.5)
        if "NHOMap" in files:
            normal = self.image(load_image(files["NHOMap"], False),
                                meters.outputs[0]).outputs["Color"]
        self.add_total("normal", normal, weight)

    def tint(self, color, image, blend):
        """위성 텍스처의 색 변화를 SatMapBlend만큼 곱한다."""
        if blend <= 0:
            return color
        tint = self.node(
            "ShaderNodeVectorMath", self.satellite,
            tuple(blend / average for average in average_color(image)),
            (1 - blend,) * 3, operation="MULTIPLY_ADD")
        return self.node("ShaderNodeVectorMath", color, tint.outputs[0],
                         operation="MULTIPLY").outputs[0]

    def finish(self):
        link = self.tree.links.new
        link(self.totals["color"], self.shader.inputs["Base Color"])
        roughness = self.node("ShaderNodeSeparateXYZ",
                              self.totals["roughness"])
        link(roughness.outputs[0], self.shader.inputs["Roughness"])
        # DirectX 노멀이라 G를 뒤집는다. NHO의 B는 높이라서 쓰지 않는다.
        slope = self.node(
            "ShaderNodeVectorMath", self.totals["normal"],
            (2, -2, 0), (-1, 1, 0), operation="MULTIPLY_ADD")
        surface = self.node("ShaderNodeNewGeometry")
        added = self.node("ShaderNodeVectorMath", slope.outputs[0],
                          surface.outputs["Normal"], operation="ADD")
        normal = self.node("ShaderNodeVectorMath", added.outputs[0],
                           operation="NORMALIZE")
        link(normal.outputs[0], self.shader.inputs["Normal"])
        self.shader.inputs["Specular IOR Level"].default_value = 0.3


def average_color(image):
    pixels = np.empty(image.size[0] * image.size[1] * 4, "f4")
    image.pixels.foreach_get(pixels)
    rgb = pixels.reshape(-1, 4)[:, :3]
    linear = np.where(rgb <= 0.04045, rgb / 12.92,
                      ((rgb + 0.055) / 1.055) ** 2.4)
    return np.maximum(linear.mean(0), 0.01).tolist()


def sample_spline(points, closed):
    """점을 지나는 곡선을 ROAD_STEP 간격으로 나눈다."""
    points = [to_blender(point) for point in points]
    count = len(points)
    if closed:
        points.append(points[0])
    result = []
    for i in range(len(points) - 1):
        start, end = points[i], points[i + 1]
        if closed:
            before, after = points[i - 1 if i else -2], points[
                (i + 2) % count]
        else:
            before = points[max(i - 1, 0)]
            after = points[min(i + 2, count - 1)]
        length = (end - start).length
        first = start + (end - before).normalized() * (length / 3)
        second = end - (after - start).normalized() * (length / 3)
        steps = max(int(length / ROAD_STEP), 1) + 1
        result += interpolate_bezier(start, first, second, end, steps)[:-1]
    result.append(points[-1])
    return np.array([(p.x, p.y) for p in result])


def build_road(number_, road, terrain, entry, material, collection):
    if len(road["points"]) < 2:
        return 0
    center = sample_spline(road["points"], road["closed"])
    steps = np.linalg.norm(np.diff(center, axis=0), axis=1)
    distance = np.concatenate([[0], np.cumsum(steps)])
    keep = np.flatnonzero(terrain.contains(center[:, 0], center[:, 1]))
    direction = np.gradient(center, axis=0)
    direction /= np.maximum(
        np.linalg.norm(direction, axis=1, keepdims=True), 1e-6)
    side = np.stack([direction[:, 1], -direction[:, 0]], -1)

    across = np.linspace(-0.5, 0.5, ROAD_COLUMNS)
    points = center[:, None] + side[:, None] * (
        across[None, :, None] * road["width"])
    height = terrain.height(points[..., 0], points[..., 1])
    # 겹치는 도로가 깜박이지 않게 순서대로 조금씩 띄운다.
    height = height + ROAD_OFFSET + 0.004 * road["sort"] + (
        0.0004 * (number_ % 10))
    versions = max(number(entry, "NumVersions", 1), 1)
    u = (across + 0.5) / versions
    v = distance / road["width"] * road["v_scale"]

    vertices, faces, uvs = [], [], []
    # 구역을 들어왔다 나가는 도로는 여러 토막이 된다.
    for run in np.split(keep, np.flatnonzero(np.diff(keep) > 1) + 1):
        if len(run) < 2:
            continue
        base = len(vertices)
        for row in run:
            for column in range(ROAD_COLUMNS):
                vertices.append((*points[row, column], height[row, column]))
                uvs.append((u[column], v[row]))
        for row in range(len(run) - 1):
            for column in range(ROAD_COLUMNS - 1):
                a = base + row * ROAD_COLUMNS + column
                faces.append((a, a + 1, a + ROAD_COLUMNS + 1,
                              a + ROAD_COLUMNS))
    if not faces:
        return 0
    mesh = bpy.data.meshes.new(f"Road_{number_}")
    mesh.from_pydata(vertices, [], faces)
    layer = mesh.uv_layers.new(name="UVMap_0")
    layer.data.foreach_set(
        "uv", np.array(uvs, "f4")[np.array(faces).ravel()].ravel())
    mesh.shade_smooth()
    mesh.materials.append(material)
    add_object(mesh.name, mesh, collection)
    return 1


def build_cables(records, materials, collection):
    curve = bpy.data.curves.new("Powerlines", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.012
    curve.bevel_resolution = 1
    count = 0
    for record in records:
        for start, end in zip(record["starts"], record["ends"]):
            start, end = to_blender(start), to_blender(end)
            # 처짐은 저장되어 있지 않아 길이의 2%로 정했다.
            sag = (end - start).length * 0.02
            spline = curve.splines.new("POLY")
            spline.points.add(16)
            for i, point in enumerate(spline.points):
                t = i / 16
                position = start.lerp(end, t)
                position.z -= 4 * sag * t * (1 - t)
                point.co = (*position, 1)
            count += 1
    if count:
        curve.materials.append(materials[records[0]["material"]])
        add_object("Powerlines", curve, collection)
    return count


def water_material():
    material = bpy.data.materials.new("Water")
    material.use_nodes = True
    tree = material.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (0.015, 0.035, 0.035, 1)
    shader.inputs["Roughness"].default_value = 0.05
    shader.inputs["IOR"].default_value = 1.33
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.8
    noise.inputs["Detail"].default_value = 6
    place = tree.nodes.new("ShaderNodeTexCoord")
    tree.links.new(place.outputs["Object"], noise.inputs["Vector"])
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    tree.links.new(noise.outputs[0], bump.inputs["Height"])
    tree.links.new(bump.outputs[0], shader.inputs["Normal"])
    return material


def build_water(manifest, terrain, collection):
    surfaces = []
    ocean = terrain.record["ocean"]
    if ocean is not None and terrain.heights.min() < ocean:
        half = manifest["size"] / 2
        surfaces.append(("Ocean", [(-half, -half), (half, -half),
                                   (half, half), (-half, half)], ocean))
    for i, lake in enumerate(manifest["lakes"]):
        if len(lake["points"]) >= 3:
            surfaces.append((
                f"Lake_{i}", [(p[0], p[2]) for p in lake["points"]],
                min(p[1] for p in lake["points"]) + lake["offset"]))
    material = water_material() if surfaces else None
    for name, outline, height in surfaces:
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(x, y, height) for x, y in outline], [],
                         [tuple(range(len(outline)))])
        if mesh.polygons[0].normal.z < 0:
            mesh.flip_normals()
        mesh.materials.append(material)
        add_object(name, mesh, collection)
    return len(surfaces)


def read_package(package):
    with open(package["file"], "rb") as file:
        header = json.loads(file.readline())
        return header, read_lods(file.read(), header)


class ModelLibrary:
    """모델과 머티리얼 조합마다 메시 하나를 만들어 함께 쓴다."""

    def __init__(self, packages, materials):
        self.packages = packages
        self.materials = materials
        self.loaded = {}
        self.meshes = {}

    def find(self, record):
        package = self.packages[record["model"]]
        chosen = tuple(
            record["materials"].get(e["name"], e["path"])
            if i in package["used"] else None
            for i, e in enumerate(package["materials"]))
        key = record["model"], chosen
        if key not in self.meshes:
            self.meshes[key] = self.build(record["model"], chosen)
        return self.meshes[key]

    def build(self, model, chosen):
        materials = [self.materials.get(path) for path in chosen]
        if model in self.loaded:
            mesh = self.loaded[model].copy()
            for i, material in enumerate(materials):
                mesh.materials[i] = material
            return mesh
        package = self.packages[model]
        _, lods = read_package(package)
        mesh = build_mesh_data(package["name"], lods[0], materials)
        self.loaded[model] = mesh
        return mesh


def group_name(kind):
    if kind == "Tree":
        return "Vegetation"
    if "Building" in kind:
        return "Buildings"
    return "Props"


def add_light():
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 4
    sun.color = (1.0, 0.94, 0.86)
    sun.angle = math.radians(0.5)
    obj = add_object("Sun", sun, bpy.context.scene.collection)
    obj.rotation_euler = (math.radians(50), 0, math.radians(40))
    world = bpy.data.worlds.new("Sky")
    world.use_nodes = True
    background = next(
        n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    sky = make_node(world.node_tree, "ShaderNodeTexSky", sun_disc=False,
                    sun_elevation=math.radians(40),
                    sun_rotation=math.radians(140))
    world.node_tree.links.new(sky.outputs[0], background.inputs["Color"])
    background.inputs["Strength"].default_value = 0.1
    bpy.context.scene.world = world


def main():
    manifest_path, output = sys.argv[sys.argv.index("--") + 1:]
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene["enfusion_source"] = manifest["source"]
    scene["enfusion_center"] = manifest["center"]

    surfaces = {manifest["terrain"]["materials"][i]
                for i in manifest["terrain"]["surfaces"]}
    water = {lake["material"] for lake in manifest["lakes"]}
    entries = manifest["materials"]
    materials = {
        path: MaterialBuilder(entry, pack=False).build()
        for path, entry in entries.items() if path not in surfaces | water}

    counts = {}
    terrain = Terrain(manifest["terrain"], manifest["center"])
    terrain.build(entries, new_collection("Terrain"))
    collection = new_collection("Roads")
    counts["Roads"] = sum(
        build_road(i, road, terrain, entries[road["material"]],
                   materials[road["material"]], collection)
        for i, road in enumerate(manifest["roads"]) if road["material"])
    counts["Powerlines"] = build_cables(
        manifest["cables"], materials, new_collection("Powerlines"))
    counts["Water"] = build_water(
        manifest, terrain, new_collection("Water"))

    library = ModelLibrary(manifest["packages"], materials)
    groups = {}
    for record in manifest["models"]:
        name = group_name(record["class"])
        if name not in groups:
            groups[name] = new_collection(name)
        mesh = library.find(record)
        obj = add_object(mesh.name, mesh, groups[name])
        obj.matrix_world = object_matrix(record["matrix"])
        for i, material in enumerate(mesh.materials):
            if material and material["enfusion_class"] == "MatTerrainObject":
                obj.material_slots[i].link = "OBJECT"
                obj.material_slots[i].material = terrain.material_at(
                    obj.location)
        counts[name] = counts.get(name, 0) + 1

    add_light()
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.shading.type = "MATERIAL"
                area.spaces.active.clip_end = 5000

    folder = str(Path(output).parent)
    images = 0
    for image in bpy.data.images:
        if image.get("enbl_ready"):
            image.filepath = bpy.path.relpath(image.filepath, start=folder)
            images += 1
    bpy.ops.wm.save_as_mainfile(filepath=output, check_existing=False,
                                relative_remap=False)
    print("\nENBL_RESULT:" + json.dumps({
        "counts": counts, "meshes": len(library.meshes),
        "materials": len(materials), "images": images, "warnings": [],
    }), flush=True)


if __name__ == "__main__":
    main()
