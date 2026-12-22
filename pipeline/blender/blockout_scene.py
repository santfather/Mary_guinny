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
from mathutils import Matrix, Vector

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


POSES = {
    "stand": {"elbow_l": 10, "elbow_r": 10},
    "sit": {"drop_h": 0.25, "leg_l": 90, "leg_r": 90, "knee_l": 90, "knee_r": 90, "elbow_l": 40, "elbow_r": 40},
    "reach": {"arm_r": 85, "elbow_l": 10},
    "arms_up": {"arm_l": 165, "arm_r": 165, "arm_l_out": 15, "arm_r_out": 15},
    "zombie": {"arm_l": 88, "arm_r": 88},
}
GAITS = {"walk": (1.3, 24.0, 0.6), "shuffle": (0.7, 12.0, 0.15)}  # шаг цикла, м; размах ног; доля рук
BUILDS = {  # торс (x, y), живот, грудь
    "average": ((0.105, 0.07), 0.0, False),
    "stocky": ((0.13, 0.1), 0.085, False),
    "slim": ((0.082, 0.055), 0.0, False),
    "female": ((0.095, 0.062), 0.0, True),
}


def pivot(name, parent, location):
    empty = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(empty)
    empty.parent, empty.location = parent, location
    empty.rotation_mode = "XYZ"
    return empty


def blob(name, parent, mat, location, scale):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=location, segments=24, ring_count=16)
    obj = bpy.context.object
    obj.scale = scale
    return finish(obj, name, parent, mat)


def add_figure(name, parent, mat, height, build="average"):
    """Манекен с суставами лицом к −Y; размеры в долях роста. Возвращает словарь шарниров."""
    h = height
    hip, thigh, shin = 0.52 * h, 0.24 * h, 0.25 * h
    torso_len, upper, fore = 0.29 * h, 0.17 * h, 0.16 * h
    (tx, ty), belly, bust = BUILDS[build]
    joints = {"_h": h, "_hip": hip}
    pelvis = joints["pelvis"] = pivot(f"{name}_pelvis", parent, (0, 0, hip))
    spine = joints["spine"] = pivot(f"{name}_spine", pelvis, (0, 0, 0))
    blob(f"{name}_torso", spine, mat, (0, 0, torso_len / 2), (tx * h, ty * h, 0.19 * h))
    if belly:
        blob(f"{name}_belly", spine, mat, (0, -ty * h * 0.55, torso_len * 0.3), (belly * h, belly * h, belly * h))
    if bust:
        for side in (1, -1):
            blob(f"{name}_bust{side}", spine, mat, (0.04 * h * side, -ty * h * 0.75, torso_len * 0.7),
                 (0.042 * h, 0.042 * h, 0.04 * h))
        bpy.ops.mesh.primitive_cone_add(radius1=0.15 * h, radius2=0.1 * h, depth=0.26 * h, location=(0, 0, -0.11 * h))
        finish(bpy.context.object, f"{name}_skirt", pelvis, mat)
    head = joints["head"] = pivot(f"{name}_neckpivot", spine, (0, 0, torso_len))
    add_limb(f"{name}_neck", head, mat, (0, 0, 0), (0, 0, 0.07 * h), 0.026 * h)
    blob(f"{name}_head", head, mat, (0, 0, 0.12 * h), (0.052 * h, 0.062 * h, 0.075 * h))
    blob(f"{name}_nose", head, mat, (0, -0.064 * h, 0.115 * h), (0.014 * h,) * 3)
    for side, sign in (("l", 1), ("r", -1)):
        leg = joints[f"leg_{side}"] = pivot(f"{name}_hip_{side}", pelvis, (0.05 * h * sign, 0, 0))
        add_limb(f"{name}_thigh_{side}", leg, mat, (0, 0, 0), (0, 0, -thigh), 0.045 * h)
        knee = joints[f"knee_{side}"] = pivot(f"{name}_knee_{side}", leg, (0, 0, -thigh))
        add_limb(f"{name}_shin_{side}", knee, mat, (0, 0, 0), (0, 0, -shin), 0.032 * h)
        add_limb(f"{name}_foot_{side}", knee, mat, (0, 0, -shin), (0, -0.09 * h, -shin), 0.026 * h)
        joints[f"foot_{side}"] = pivot(f"{name}_footpoint_{side}", knee, (0, -0.05 * h, -shin))
        arm = joints[f"arm_{side}"] = pivot(f"{name}_shoulder_{side}", spine, (0.115 * h * sign, 0, torso_len * 0.9))
        add_limb(f"{name}_arm_{side}", arm, mat, (0, 0, 0), (0, 0, -upper), 0.029 * h)
        elbow = joints[f"elbow_{side}"] = pivot(f"{name}_elbow_{side}", arm, (0, 0, -upper))
        add_limb(f"{name}_forearm_{side}", elbow, mat, (0, 0, 0), (0, 0, -fore), 0.024 * h)
        joints[f"hand_{side}"] = pivot(f"{name}_hand_{side}", elbow, (0, 0, -fore - 0.03 * h))
    return joints


def ease(x: float) -> float:
    return x * x * (3 - 2 * x)


def limb_angles(item: dict, frame: int, frames: int) -> dict:
    """Углы суставов на кадре: поза + ключи (плавно между ключами)."""
    base = dict(POSES[item["pose"]])
    keyed = [(round(k["t"] * (frames - 1)) + 1, {**base, **(k.get("limbs") or {})}) for k in item["keys"]]
    if frame <= keyed[0][0]:
        return keyed[0][1]
    for (f0, a0), (f1, a1) in zip(keyed, keyed[1:]):
        if f0 <= frame <= f1:
            w = ease((frame - f0) / max(1, f1 - f0))
            return {j: a0.get(j, 0.0) * (1 - w) + a1.get(j, 0.0) * w for j in set(a0) | set(a1)}
    return keyed[-1][1]


def pose_frame(joints: dict, angles: dict, phase: float, gait: str) -> None:
    """Ставит шарниры. Вперёд = к −Y; колени сгибаются назад, локти вперёд."""
    a = dict(angles)
    if gait in GAITS:
        _, swing, arms = GAITS[gait]
        s = math.sin(phase)
        a["leg_l"] = a.get("leg_l", 0) + swing * s
        a["leg_r"] = a.get("leg_r", 0) - swing * s
        a["knee_l"] = a.get("knee_l", 0) + 1.6 * swing * max(0.0, s)
        a["knee_r"] = a.get("knee_r", 0) + 1.6 * swing * max(0.0, -s)
        a["arm_l"] = a.get("arm_l", 0) - arms * swing * s
        a["arm_r"] = a.get("arm_r", 0) + arms * swing * s
    r = math.radians
    joints["spine"].rotation_euler = (r(a.get("spine", 0)), 0, 0)
    joints["head"].rotation_euler = (r(a.get("head", 0)), 0, r(a.get("head_turn", 0)))
    joints["pelvis"].location = (0, 0, joints["_hip"] - a.get("drop", 0.0) - a.get("drop_h", 0.0) * joints["_h"])
    for side, sign in (("l", 1), ("r", -1)):
        joints[f"leg_{side}"].rotation_euler = (-r(a.get(f"leg_{side}", 0)), 0, 0)
        joints[f"knee_{side}"].rotation_euler = (r(a.get(f"knee_{side}", 0)), 0, 0)
        joints[f"arm_{side}"].rotation_euler = (-r(a.get(f"arm_{side}", 0)), -sign * r(a.get(f"arm_{side}_out", 0)), 0)
        joints[f"elbow_{side}"].rotation_euler = (-r(a.get(f"elbow_{side}", 0)), 0, 0)


def bake_figures(scene, figures: list, frames: int) -> None:
    """Покадрово: суставы по ключам и походка по пройденному пути."""
    travelled = {id(j): 0.0 for _, _, j in figures}
    last = {}
    for frame in range(1, frames + 1):
        scene.frame_set(frame)
        for item, empty, joints in figures:
            here = empty.matrix_world.translation.copy()
            prev = last.get(id(joints))
            if prev is not None:
                travelled[id(joints)] += (Vector((here.x, here.y, 0)) - Vector((prev.x, prev.y, 0))).length
            last[id(joints)] = here
            stride = GAITS.get(item["gait"], (1.0,))[0]
            pose_frame(joints, limb_angles(item, frame, frames), 2 * math.pi * travelled[id(joints)] / stride, item["gait"])
            for key, node in joints.items():
                if key.startswith("_") or key.startswith(("hand", "foot")):
                    continue
                node.keyframe_insert("rotation_euler", frame=frame)
                if key == "pelvis":
                    node.keyframe_insert("location", frame=frame)


def bake_attachments(scene, attached: list, rigs: dict, frames: int) -> None:
    """Предмет с момента from_t прыгает основанием в шарнир и едет за ним, сохраняя свой наклон."""
    for item, empty in attached:
        link = item["attach"]
        joint = rigs[link["to"]][link["joint"] if link["joint"] != "body" else "pelvis"]
        start = round(link["from_t"] * (frames - 1)) + 1
        scene.frame_set(start)
        snapped = Matrix.Translation(joint.matrix_world.translation) @ empty.matrix_world.to_quaternion().to_matrix().to_4x4()
        offset = joint.matrix_world.inverted() @ snapped
        for frame in range(start, frames + 1):
            scene.frame_set(frame)
            world = joint.matrix_world @ offset
            loc, rot, _ = world.decompose()
            empty.location, empty.rotation_euler = loc, rot.to_euler("XYZ")
            empty.keyframe_insert("location", frame=frame)
            empty.keyframe_insert("rotation_euler", frame=frame)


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

    rigs, figures, attached = {}, [], []
    for index, item in enumerate(scene_data["objects"]):
        name = f"{index:02d}_{item['name']}"
        shade = item["shade"]
        mat = material(f"mary_{name}", tuple(item.get("color") or (shade, shade, shade)))
        empty = bpy.data.objects.new(name, None)
        scene.collection.objects.link(empty)
        if item["kind"] == "figure":
            rigs[item["name"]] = add_figure(name, empty, mat, item["height"], item.get("build", "average"))
            figures.append((item, empty, rigs[item["name"]]))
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
        if item.get("attach"):
            attached.append((item, empty))

    bake_figures(scene, figures, scene_data["frames"])
    bake_attachments(scene, attached, rigs, scene_data["frames"])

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
