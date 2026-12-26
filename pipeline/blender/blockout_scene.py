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
from bpy_extras.object_utils import world_to_camera_view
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
        track(leg, f"hip_{side}")
        track(knee, f"knee_{side}")
        track(pivot(f"{name}_ankle_{side}", knee, (0, 0, -shin)), f"ankle_{side}")
        arm = joints[f"arm_{side}"] = pivot(f"{name}_shoulder_{side}", spine, (0.115 * h * sign, 0, torso_len * 0.9))
        add_limb(f"{name}_arm_{side}", arm, mat, (0, 0, 0), (0, 0, -upper), 0.029 * h)
        elbow = joints[f"elbow_{side}"] = pivot(f"{name}_elbow_{side}", arm, (0, 0, -upper))
        add_limb(f"{name}_forearm_{side}", elbow, mat, (0, 0, 0), (0, 0, -fore), 0.024 * h)
        joints[f"hand_{side}"] = pivot(f"{name}_hand_{side}", elbow, (0, 0, -fore - 0.03 * h))
        track(arm, f"shoulder_{side}")
        track(elbow, f"elbow_{side}")
        track(pivot(f"{name}_wrist_{side}", elbow, (0, 0, -fore)), f"wrist_{side}")
    return joints


def scene_fps() -> float:
    return bpy.context.scene.render.fps


def track(node, joint: str, kind: str = "human") -> None:
    """Метка сустава: по ней кадр за кадром пишется `joints.json` — образец для сверки поз (§4.39)."""
    node["mary_joint"], node["mary_kind"] = joint, kind


# Кости рига библиотеки → суставы сверки и точки крепления предметов.
RIGS = {
    "quaternius_ual": {
        "feet": ("DEF-toe.L", "DEF-toe.R"),
        "track": {
            "shoulder": "DEF-upper_arm", "elbow": "DEF-forearm", "wrist": "DEF-hand",
            "hip": "DEF-thigh", "knee": "DEF-shin", "ankle": "DEF-foot",
        },
        "attach": {
            "hand_l": "DEF-hand.L", "hand_r": "DEF-hand.R", "foot_l": "DEF-toe.L", "foot_r": "DEF-toe.R",
            "head": "DEF-head", "pelvis": "DEF-hips",
        },
    },
    # Морда к +X, у костей нет имён сторон: левая сторона — +Y.
    "quaternius_quadruped": {
        "turn": -90, "centre": "Bone.001", "withers": "Bone.002",
        "feet": ("Bone.016", "Bone.019", "Bone.010", "Bone.013"),
        # Доля длины кости: Apple Vision ставит локоть и колено зверя не в начало кости, а ниже.
        "track_exact": {
            "front_elbow_l": ("Bone.017", 0.26), "front_knee_l": ("Bone.018", 0.21), "front_paw_l": ("Bone.019", 0),
            "front_elbow_r": ("Bone.014", 0.26), "front_knee_r": ("Bone.015", 0.21), "front_paw_r": ("Bone.016", 0),
            "back_elbow_l": ("Bone.008", 0.7), "back_knee_l": ("Bone.009", 0.53), "back_paw_l": ("Bone.010", 0),
            "back_elbow_r": ("Bone.011", 0.7), "back_knee_r": ("Bone.012", 0.53), "back_paw_r": ("Bone.013", 0),
        },
        "attach": {"head": "Bone.003", "pelvis": "Bone"},
    },
    # Птицы: клюв к +Y, летят, поэтому точка опоры — туловище, а не пол.
    "quaternius_eagle": {"turn": 180, "centre": "Bone", "attach": {"head": "Bone.003", "pelvis": "Bone"}},
    "mujtaba_pigeon": {
        "turn": 180, "centre": "thorax-bone", "attach": {"head": "face-bone", "pelvis": "thorax-bone"},
    },
}
BLEND_FPS = 24  # в .blend наборов время в кадрах 24 fps; glTF импортёр пересчитывает сам
SKIN = 1.2  # спина зверя выше кости холки


def bone_point(name, armature, bone, along=0.0):
    """Пустышка на кости (0 — начало, 1 — конец); едет вместе с ней."""
    node = pivot(name, armature, (0, 0, 0))
    node.parent_type, node.parent_bone = "BONE", bone
    # Начало координат у ребёнка кости — её конец, ось Y вдоль кости.
    node.location = (0, (along - 1) * armature.data.bones[bone].length, 0)
    return node


def load_gltf(motion):
    objects, actions = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=motion["file"])
    added = [obj for obj in bpy.data.objects if obj not in objects]
    armature = next(obj for obj in added if obj.type == "ARMATURE")
    # Кроме меша, импортёр кладёт фигуры-подсказки для костей: их в кадре быть не должно.
    meshes = [obj for obj in added if obj.type == "MESH" and obj.find_armature() == armature]
    for obj in added:
        if obj.type == "MESH" and obj not in meshes:
            bpy.data.objects.remove(obj)
    # Второй такой же импорт получает имена с хвостом .001.
    clips = (act for act in bpy.data.actions if act not in actions)
    return armature, meshes, next((act for act in clips if act.name.split(".")[0] == motion["action"]), None)


def load_blend(motion):
    """Из чужого .blend берём только скелет, меш и движение, названные в каталоге."""
    with bpy.data.libraries.load(motion["file"], link=False) as (source, target):
        target.objects = list(motion["objects"])
        target.actions = [name for name in source.actions if name == motion["action"]]
    armature, *meshes = target.objects
    for obj in (armature, *meshes):
        bpy.context.scene.collection.objects.link(obj)
        obj.hide_render = obj.hide_viewport = False
    return armature, meshes, next(iter(target.actions), None)


def surface(meshes):
    """Точки мешей на текущем кадре, со скелетом и модификаторами."""
    graph = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in meshes:
        ready = obj.evaluated_get(graph)
        points += [ready.matrix_world @ vertex.co for vertex in ready.to_mesh().vertices]
        ready.to_mesh_clear()
    return points


def fit_animal(scaled, armature, meshes, rig, size) -> None:
    """Зверь мордой к −Y, серединой над точкой фигуры; размер — холка, у птиц длина тела."""
    bones = armature.data.bones
    if "withers" in rig:
        native = (armature.matrix_world @ bones[rig["withers"]].head_local).z * SKIN
    else:
        along = [point.y for point in surface(meshes)]
        native = max(along) - min(along)
    centre = armature.matrix_world @ bones[rig["centre"]].head_local
    armature.location -= Vector((centre.x, centre.y, 0 if "withers" in rig else centre.z))
    scaled.scale = (size / native,) * 3
    scaled.rotation_euler = (0, 0, math.radians(rig["turn"]))


def stand_on_floor(scene, scaled, meshes, motion) -> None:
    """Лапы на полу: у наборов они чуть утоплены, берём среднюю нижнюю точку за цикл."""
    strip, (first, last) = motion["_strip"], motion["_range"]
    lows = []
    for step in range(8):
        strip.strip_time = first + (last - first) * step / 8
        scene.frame_set(1)
        lows.append(min(point.z for point in surface(meshes)))
    scaled.location.z -= sum(lows) / len(lows)


def add_library_figure(name, parent, mat, height, motion):
    """Герой из библиотеки движений: свой меш и риг, лицом к −Y, размер подгоняется."""
    rig = RIGS[motion["rig"]]
    animal = "turn" in rig
    armature, meshes, clip = (load_blend if animal else load_gltf)(motion)
    if clip is None:
        raise SystemExit(f"в файле библиотеки нет движения {motion['action']}")
    data = armature.animation_data or armature.animation_data_create()
    for nla in list(data.nla_tracks):
        data.nla_tracks.remove(nla)
    data.action = None
    for bone in armature.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    scaled = pivot(f"{name}_scale", parent, (0, 0, 0))
    if animal:
        fit_animal(scaled, armature, meshes, rig, height)
    else:
        corners = [(obj.matrix_world @ Vector(corner)).z for obj in meshes for corner in obj.bound_box]
        scaled.scale = (height / (max(corners) - min(corners)),) * 3
    root = armature
    while root.parent is not None:
        root = root.parent
    root.parent = scaled
    for obj in meshes:
        obj.name = f"{name}_{obj.name}"
        obj.data.materials.clear()
        obj.data.materials.append(mat)

    joints = {key: bone_point(f"{name}_{key}", armature, bone, along=float(key.startswith("hand")))
              for key, bone in rig["attach"].items()}
    tracked = {f"{joint}_{side.lower()}": (f"{bone}.{side}", 0) for joint, bone in rig.get("track", {}).items() for side in "LR"}
    for joint, (bone, along) in (tracked | rig.get("track_exact", {})).items():
        track(bone_point(f"{name}_{joint}", armature, bone, along), joint, motion["group"])

    nla = data.nla_tracks.new()
    nla.name = "library"
    first, last = clip.frame_range
    strip = nla.strips.new(motion["action"], 1, clip)
    if clip.slots:
        strip.action_slot = clip.slots[0]
    strip.extrapolation = "HOLD"
    strip.use_animated_time = True
    motion["_strip"], motion["_range"], motion["_armature"] = strip, (first, last), armature
    motion["_rate"] = BLEND_FPS / scene_fps() if animal else 1.0
    if "withers" in rig:
        stand_on_floor(bpy.context.scene, scaled, meshes, motion)
    return joints


def stride_table(scene, motion: dict) -> list[float]:
    """Путь, который стопы проходят за каждый кадр цикла: по нему шаги не скользят."""
    strip, (first, last), armature = motion["_strip"], motion["_range"], motion["_armature"]
    feet = RIGS[motion["rig"]]["feet"]
    count = int(round(last - first))
    points = []
    for step in range(count + 1):
        strip.strip_time = first + step
        scene.frame_set(1)
        points.append([(armature.matrix_world @ armature.pose.bones[bone].head).copy() for bone in feet])
    path = [0.0]
    for before, after in zip(points, points[1:]):
        # Опорная — та, что ниже; фигура стоит в начале координат лицом к −Y, опора едет к +Y.
        planted = min(range(len(feet)), key=lambda index: before[index].z + after[index].z)
        path.append(path[-1] + max(after[planted].y - before[planted].y, 1e-5))
    return path


def clip_step(path: list[float], distance: float) -> float:
    """Кадр цикла, на котором стопы прошли `distance` (дробный)."""
    rest = distance % path[-1]
    index = next(i for i in range(1, len(path)) if path[i] >= rest)
    return index - 1 + (rest - path[index - 1]) / (path[index] - path[index - 1])


def bake_library(scene, moving: list, frames: int) -> None:
    """Время клипа по кадрам: ходьба — по пройденному пути, остальное — по часам."""
    where = {}
    for frame in range(1, frames + 1):
        scene.frame_set(frame)
        for item, empty, _ in moving:
            where.setdefault(id(item), []).append(empty.matrix_world.translation.xy.copy())
    for item, _, path in moving:
        motion, points = item["motion"], where[id(item)]
        strip, (first, last) = motion["_strip"], motion["_range"]
        total = sum((b - a).length for a, b in zip(points, points[1:]))
        by_distance = path is not None and total > 0.05
        travelled = 0.0
        for index in range(frames):
            if index:
                travelled += (points[index] - points[index - 1]).length
            step = clip_step(path, travelled) if by_distance else index * motion["speed"] * motion["_rate"]
            if not by_distance:
                step = step % (last - first) if motion["loop"] else min(step, last - first)
            strip.strip_time = first + step
            strip.keyframe_insert("strip_time", frame=index + 1)
        for curve in strip.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def export_joints(scene, out: Path) -> None:
    """Экранные точки суставов по кадрам: x, y в долях кадра от левого верхнего угла."""
    figures: dict[str, dict] = {}
    nodes = [(obj, obj["mary_joint"]) for obj in scene.objects if "mary_joint" in obj]
    if not nodes:
        return
    owners, kinds = {}, {}
    for obj, _ in nodes:
        top = obj
        while top.parent is not None:
            top = top.parent
        owners[obj.name] = top.name.split("_", 1)[-1]  # «00_герой» → «герой»
        kinds[owners[obj.name]] = obj.get("mary_kind", "human")
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        for obj, joint in nodes:
            view = world_to_camera_view(scene, scene.camera, obj.matrix_world.translation)
            seen = view.z > 0 and 0 <= view.x <= 1 and 0 <= view.y <= 1
            tracks = figures.setdefault(owners[obj.name], {})
            tracks.setdefault(joint, []).append([round(view.x, 4), round(1 - view.y, 4)] if seen else None)
    data = {"width": scene.render.resolution_x, "height": scene.render.resolution_y,
            "figures": [{"name": name, "kind": kinds[name], "joints": joints} for name, joints in figures.items()]}
    (out / "joints.json").write_text(json.dumps(data), "utf-8")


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
    # До импорта движений: glTF переводит секунды в кадры по FPS сцены.
    scene.render.fps = scene_data["fps"]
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

    rigs, figures, attached, moving = {}, [], [], []
    for index, item in enumerate(scene_data["objects"]):
        name = f"{index:02d}_{item['name']}"
        shade = item["shade"]
        mat = material(f"mary_{name}", tuple(item.get("color") or (shade, shade, shade)))
        empty = bpy.data.objects.new(name, None)
        scene.collection.objects.link(empty)
        if item["kind"] == "figure" and item.get("motion"):
            motion = item["motion"]
            rigs[item["name"]] = add_library_figure(name, empty, mat, item["height"], motion)
            moving.append((item, empty, stride_table(scene, motion) if motion["travel"] else None))
        elif item["kind"] == "figure":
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
    bake_library(scene, moving, scene_data["frames"])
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
    export_joints(scene, args.out)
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
