"""Черновик шота в Blender: серые болванки + камера → серые кадры и depth-кадры.

Запускается только самим Blender (`bpy`), без интерфейса:

    Blender --background --factory-startup --python-exit-code 1 \
        --python pipeline/blender/blockout_scene.py -- --scene scene.json --out DIR

На входе — JSON-описание (схема в `backend/app/blockout.py`), произвольный код не
исполняется. На выходе `gray_####.png`, `depth_####.png` и `scene.blend` для ручной правки;
с `--blend FILE` вместо JSON рендерится уже поправленная человеком сцена.
Глубина — обратная (ближе = светлее), нормирована один раз на весь клип.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

DEPTH_MATERIAL = "mary_depth"


def material(name: str, color) -> bpy.types.Material:
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = 0.9
    return mat


def finish(obj, name, parent, mat):
    obj.name = name
    obj.data.materials.append(mat)
    obj.parent = parent
    return obj


def add_box(name, parent, mat, size, center):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    obj = bpy.context.object
    obj.scale = size
    return finish(obj, name, parent, mat)


def add_limb(name, parent, mat, start, end, radius):
    """Конечность — цилиндр между двумя точками с шарами на концах."""
    start, end = Vector(start), Vector(end)
    direction = end - start
    bpy.ops.mesh.primitive_cylinder_add(
        radius=radius, depth=direction.length, location=(start + end) / 2, vertices=20
    )
    obj = bpy.context.object
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    finish(obj, name, parent, mat)
    for index, point in enumerate((start, end)):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=point, segments=20, ring_count=12)
        finish(bpy.context.object, f"{name}_{index}", parent, mat)


def add_figure(name, parent, mat, height, pose):
    """Манекен лицом к −Y; размеры в долях роста."""
    h = height
    sit = pose == "sit"
    hip = 0.27 * h if sit else 0.52 * h
    shoulder, head = hip + 0.29 * h, hip + 0.41 * h
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(0, 0, head), segments=24, ring_count=16)
    skull = bpy.context.object
    skull.scale = (0.052 * h, 0.062 * h, 0.075 * h)
    finish(skull, f"{name}_head", parent, mat)
    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=0.014 * h, location=(0, -0.064 * h, head - 0.005 * h), segments=12, ring_count=8
    )
    finish(bpy.context.object, f"{name}_nose", parent, mat)
    add_limb(f"{name}_neck", parent, mat, (0, 0, shoulder), (0, 0, head - 0.05 * h), 0.026 * h)
    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=1, location=(0, 0, (hip + shoulder) / 2), segments=24, ring_count=16
    )
    torso = bpy.context.object
    torso.scale = (0.105 * h, 0.07 * h, 0.19 * h)
    finish(torso, f"{name}_torso", parent, mat)
    for side, sign in (("l", 1), ("r", -1)):
        x_hip, x_sh = 0.05 * h * sign, 0.115 * h * sign
        if sit:
            knee, foot = (x_hip, -0.24 * h, hip), (x_hip, -0.24 * h, 0.03 * h)
        else:
            knee, foot = (x_hip, 0, 0.28 * h), (x_hip, 0, 0.03 * h)
        add_limb(f"{name}_thigh_{side}", parent, mat, (x_hip, 0, hip), knee, 0.045 * h)
        add_limb(f"{name}_shin_{side}", parent, mat, knee, foot, 0.032 * h)
        toe = (foot[0], foot[1] - 0.09 * h, foot[2])
        add_limb(f"{name}_foot_{side}", parent, mat, foot, toe, 0.026 * h)
        elbow = (x_sh * 1.15, 0.0, shoulder - 0.17 * h)
        hand = (x_sh * 1.1, -0.05 * h, shoulder - 0.32 * h)
        if pose == "arms_up":
            elbow, hand = (x_sh * 1.5, 0, shoulder + 0.1 * h), (x_sh * 1.3, 0, shoulder + 0.27 * h)
        elif pose == "zombie":
            elbow, hand = (x_sh * 0.9, -0.15 * h, shoulder - 0.02 * h), (x_sh * 0.8, -0.31 * h, shoulder)
        elif pose == "reach" and side == "r":
            elbow, hand = (x_sh, -0.15 * h, shoulder - 0.04 * h), (x_sh, -0.31 * h, shoulder)
        elif sit:
            hand = (x_sh * 0.8, -0.17 * h, hip + 0.06 * h)
        add_limb(f"{name}_arm_{side}", parent, mat, (x_sh, 0, shoulder), elbow, 0.029 * h)
        add_limb(f"{name}_forearm_{side}", parent, mat, elbow, hand, 0.024 * h)


def build(scene_data: dict) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    grey = material("mary_wall", (0.62, 0.62, 0.62))
    room = scene_data.get("room")
    root = bpy.data.objects.new("room", None)
    scene.collection.objects.link(root)
    if room:
        w, d, h = room["width"], room["depth"], room["height"]
        t = 0.1
        add_box("floor", root, grey, (w, d, t), (0, 0, -t / 2))
        add_box("wall_back", root, grey, (w, t, h), (0, d / 2 + t / 2, h / 2))
        add_box("wall_left", root, grey, (t, d, h), (-w / 2 - t / 2, 0, h / 2))
        add_box("wall_right", root, grey, (t, d, h), (w / 2 + t / 2, 0, h / 2))
    else:
        add_box("floor", root, grey, (200, 200, 0.1), (0, 0, -0.05))

    for index, item in enumerate(scene_data["objects"]):
        name = f"{index:02d}_{item['name']}"
        shade = item["shade"]
        mat = material(f"mary_{name}", (shade, shade, shade))
        empty = bpy.data.objects.new(name, None)
        scene.collection.objects.link(empty)
        if item["kind"] == "figure":
            add_figure(name, empty, mat, item["height"], item["pose"])
        else:
            sx, sy, sz = item["size"]
            if item["kind"] == "box":
                add_box(f"{name}_mesh", empty, mat, (sx, sy, sz), (0, 0, sz / 2))
            else:
                maker = {
                    "cylinder": lambda: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1),
                    "sphere": lambda: bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5),
                }[item["kind"]]
                maker()
                obj = bpy.context.object
                obj.location, obj.scale = (0, 0, sz / 2), (sx, sy, sz)
                finish(obj, f"{name}_mesh", empty, mat)
        for key in item["keys"]:
            frame = round(key["t"] * (scene_data["frames"] - 1)) + 1
            empty.location = key["position"]
            # Сначала наклон вокруг основания (локальная X), потом поворот по курсу.
            empty.rotation_euler = (math.radians(key.get("tilt", 0.0)), 0, math.radians(key["turn"]))
            empty.keyframe_insert("location", frame=frame)
            empty.keyframe_insert("rotation_euler", frame=frame)

    camera_data = bpy.data.cameras.new("camera")
    camera = bpy.data.objects.new("camera", camera_data)
    target = bpy.data.objects.new("camera_target", None)
    for obj in (camera, target):
        scene.collection.objects.link(obj)
    track = camera.constraints.new("TRACK_TO")
    track.target, track.track_axis, track.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
    for key in scene_data["camera"]["keys"]:
        frame = round(key["t"] * (scene_data["frames"] - 1)) + 1
        camera.location, target.location, camera_data.lens = key["position"], key["look_at"], key["lens"]
        camera.keyframe_insert("location", frame=frame)
        target.keyframe_insert("location", frame=frame)
        camera_data.keyframe_insert("lens", frame=frame)
    scene.camera = camera

    light = scene_data["light"]
    sun_data = bpy.data.lights.new("key_light", "AREA")
    sun_data.energy, sun_data.size = light["power"], 1.5
    sun = bpy.data.objects.new("key_light", sun_data)
    scene.collection.objects.link(sun)
    sun.location = light["position"]
    aim = sun.constraints.new("TRACK_TO")
    aim.target, aim.track_axis, aim.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.25, 0.25, 0.25, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = light["ambient"]
    scene.world = world

    render = scene.render
    render.resolution_x, render.resolution_y = scene_data["width"], scene_data["height"]
    render.resolution_percentage = 100
    render.fps = scene_data["fps"]
    scene.frame_start, scene.frame_end = 1, scene_data["frames"]


def depth_range(scene) -> tuple[float, float]:
    """Ближняя/дальняя поверхность по лучам камеры на нескольких кадрах."""
    values: list[float] = []
    frames = {round(scene.frame_start + (scene.frame_end - scene.frame_start) * i / 6) for i in range(7)}
    for frame in sorted(frames):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(graph)
        matrix = camera.matrix_world
        corners = camera.data.view_frame(scene=scene)
        right, bottom_right = corners[0], corners[1]
        bottom_left, left = corners[2], corners[3]
        forward = (matrix.to_3x3() @ Vector((0, 0, -1))).normalized()
        for ix in range(33):
            for iy in range(33):
                u, v = ix / 32, iy / 32
                point = (left.lerp(right, u)).lerp(bottom_left.lerp(bottom_right, u), v)
                ray = (matrix.to_3x3() @ point).normalized()
                hit, location, *_ = scene.ray_cast(graph, matrix.translation, ray)
                if hit:
                    values.append((location - matrix.translation).dot(forward))
    if not values:
        raise SystemExit("в кадре нет ни одного объекта: проверь камеру")
    near, far = max(0.05, min(values)), max(values)
    return near, max(far, near * 1.05)


def depth_material(near: float, far: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(DEPTH_MATERIAL)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    view = tree.nodes.new("ShaderNodeCameraData")
    inverse = tree.nodes.new("ShaderNodeMath")
    inverse.operation = "DIVIDE"
    inverse.inputs[0].default_value = 1.0
    ranged = tree.nodes.new("ShaderNodeMapRange")
    ranged.inputs["From Min"].default_value = 1 / far
    ranged.inputs["From Max"].default_value = 1 / near
    emission = tree.nodes.new("ShaderNodeEmission")
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(view.outputs["View Z Depth"], inverse.inputs[1])
    tree.links.new(inverse.outputs[0], ranged.inputs["Value"])
    tree.links.new(ranged.outputs["Result"], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    return mat


def render_pass(scene, out: Path, prefix: str) -> None:
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = str(out / f"{prefix}_")
    bpy.ops.render.render(animation=True)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:]
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--scene", type=Path)
    source.add_argument("--blend", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    for name in ("width", "height", "frames", "fps"):
        parser.add_argument(f"--{name}", type=int, help="для --blend: параметры шота важнее сцены")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.scene:
        build(json.loads(args.scene.read_text("utf-8")))
        bpy.ops.wm.save_as_mainfile(filepath=str(args.out / "scene.blend"))
    else:
        # use_scripts=False: встроенные в .blend скрипты и драйверы не исполняются.
        bpy.ops.wm.open_mainfile(filepath=str(args.blend), use_scripts=False)
    scene = bpy.context.scene
    if scene.camera is None:
        raise SystemExit("в сцене нет камеры")
    if args.blend:
        render = scene.render
        render.resolution_x = args.width or render.resolution_x
        render.resolution_y = args.height or render.resolution_y
        render.resolution_percentage = 100
        render.fps, render.fps_base = args.fps or render.fps, 1.0
        scene.frame_step = 1
        if args.frames:
            scene.frame_start, scene.frame_end = 1, args.frames
        render.use_compositing = render.use_sequencer = False
    near, far = depth_range(scene)
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 16
    scene.view_settings.view_transform = "Standard"
    render_pass(scene, args.out, "gray")
    scene.view_layers[0].material_override = depth_material(near, far)
    scene.world = None
    scene.eevee.taa_render_samples = 4
    scene.view_settings.view_transform = "Raw"
    render_pass(scene, args.out, "depth")
    info = {"near_m": round(near, 3), "far_m": round(far, 3), "frames": scene.frame_end - scene.frame_start + 1,
            "blender": bpy.app.version_string}
    (args.out / "info.json").write_text(json.dumps(info), "utf-8")


main()
