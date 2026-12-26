"""§4.37: черновик шота в Blender и рендер по его глубине."""

from __future__ import annotations

import json
import shutil
import stat
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from app.blockout import SCENE_SCRIPT, BlockoutScene, find_blender
from app.storage import BlobStore

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="нужен ffmpeg")

SCENE = {
    "width": 256,
    "height": 256,
    "objects": [{"name": "man", "kind": "figure", "keys": [{"position": [0, 0, 0]}]}],
    "camera": {"keys": [{"position": [0, -4, 1.5], "look_at": [0, 0, 1]}]},
}

# Подставной Blender: читает те же аргументы и кладёт те же файлы, что настоящий скрипт.
FAKE_BLENDER = """#!{python}
import json, sys
from pathlib import Path
from PIL import Image
args = sys.argv[sys.argv.index("--") + 1:]
opt = dict(zip(args[::2], args[1::2]))
out = Path(opt["--out"]); out.mkdir(parents=True)
if "--scene" in opt:
    data = json.loads(Path(opt["--scene"]).read_text())
    width, height, frames = data["width"], data["height"], data["frames"]
    (out / "scene.blend").write_bytes(b"BLENDER-original")
    shade = 90
else:
    assert Path(opt["--blend"]).read_bytes() == b"BLENDER-edited"
    width, height, frames = (int(opt[k]) for k in ("--width", "--height", "--frames"))
    shade = 160
for name in ("gray", "depth"):
    for index in range(1, frames + 1):
        Image.new("RGB", (width, height), (shade,) * 3).save(out / f"{{name}}_{{index:04d}}.png")
(out / "joints.json").write_text(json.dumps({{"width": width, "height": height, "figures": [
    {{"name": "man", "joints": {{f"j{{i}}": [[0.1 * i, 0.2 * i]] * frames for i in range(1, 5)}}}}]}}))
(out / "info.json").write_text(json.dumps({{"near_m": 1, "far_m": 5, "blender": "fake"}}))
"""


@pytest.fixture
def fake_blender(api_client, tmp_path: Path) -> Path:
    import sys

    path = tmp_path / "blender"
    path.write_text(FAKE_BLENDER.format(python=sys.executable), "utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    settings = api_client.app.state.settings
    api_client.app.state.settings = settings.model_copy(
        update={"blender_binary": path, "blockout_edit_dir": tmp_path / "edit"}
    )
    yield path
    api_client.app.state.settings = settings


def _stored_bytes(api_client, conn: Connection, content_url: str) -> bytes:
    key = conn.execute(
        text("SELECT storage_key FROM artifacts WHERE id = :id"),
        {"id": uuid.UUID(content_url.split("/")[3])},
    ).scalar_one()
    return BlobStore(api_client.app.state.settings.storage_root).read_bytes(key)


def _set_frames(conn: Connection, shot_id: uuid.UUID, frames: int) -> None:
    conn.execute(
        text("UPDATE shots SET target_duration_frames = :f, timeline_fps = 24 WHERE id = :id"),
        {"f": frames, "id": shot_id},
    )


def _make_ready(api_client, conn: Connection, shot_id: uuid.UUID) -> None:
    """Стартовый кадр и промпт минимумом записей: сам их выбор проверяют другие тесты."""

    attempt, artifact = uuid.uuid4(), uuid.uuid4()
    conn.execute(
        text("INSERT INTO render_attempts (id, shot_id, kind, status) VALUES (:a, :s, 'keyframe', 'completed')"),
        {"a": attempt, "s": shot_id},
    )
    conn.execute(
        text(
            "INSERT INTO artifacts (id, attempt_id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, :a, 'attempt', 'keyframe', 'aa/start.png', :sha, 1, 'image/png')"
        ),
        {"id": artifact, "a": attempt, "sha": "a" * 64},
    )
    conn.execute(
        text(
            "UPDATE shots SET start_keyframe_artifact_id = :f, start_keyframe_attempt_id = :a WHERE id = :s"
        ),
        {"f": artifact, "a": attempt, "s": shot_id},
    )
    conn.execute(
        text(
            "INSERT INTO prompt_revisions (shot_id, prompt_type, version, prompt)"
            " VALUES (:s, 'motion', 1, 'test prompt')"
        ),
        {"s": shot_id},
    )


def _token(api_client) -> dict[str, str]:
    return {"X-Worker-Token": api_client.app.state.settings.worker_token}


@needs_ffmpeg
def test_blockout_drives_render(api_client, conn: Connection, shot_id, fake_blender) -> None:
    _set_frames(conn, shot_id, 9)
    created = api_client.post(f"/api/shots/{shot_id}/blockouts", json=SCENE)
    assert created.status_code == 201, created.text
    item = created.json()
    assert (item["frames"], item["fps"], item["edited_in_blender"]) == (9, 24, False)
    # Артефакты читает отдельная сессия без тестовой транзакции, поэтому смотрим в storage.
    stored = {
        key: _stored_bytes(api_client, conn, item[key]) for key in ("gray_content_url", "depth_content_url")
    }
    assert all(body[4:8] == b"ftyp" for body in stored.values())

    listed = api_client.get(f"/api/shots/{shot_id}/blockouts").json()
    assert listed["blender_available"] is True
    assert [entry["attempt_id"] for entry in listed["items"]] == [item["attempt_id"]]

    reference = conn.execute(
        text("SELECT role, status FROM reference_assets WHERE id = :id"),
        {"id": uuid.UUID(item["frame_reference_id"])},
    ).one()
    assert tuple(reference) == ("blockout_frame", "draft")

    # Черновик — не дубль: утвердить его нельзя.
    approve = api_client.post(f"/api/shots/{shot_id}/attempts/{item['attempt_id']}/approve")
    assert approve.status_code == 409

    _make_ready(api_client, conn, shot_id)
    body = {"blockout_attempt_id": item["attempt_id"], "seed": 5}
    both = api_client.post(f"/api/shots/{shot_id}/render", json={**body, "audio_start_s": 1})
    assert both.status_code == 422
    queued = api_client.post(f"/api/shots/{shot_id}/render", json=body)
    assert queued.status_code == 202, queued.text

    claim = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "w1", "kinds": ["render_video"]},
        headers=_token(api_client),
    ).json()
    inputs = claim["inputs"]
    assert (inputs["width"], inputs["height"], inputs["frames"]) == (256, 256, 9)
    control = inputs["control"]
    assert (control["type"], control["strength"]) == ("depth", 1.0)
    content = api_client.get(control["content_url"], headers=_token(api_client))
    assert content.status_code == 200
    assert content.content == stored["depth_content_url"]

    # Пока воркер занят, второй тяжёлый процесс не стартует.
    busy = api_client.post(f"/api/shots/{shot_id}/blockouts", json=SCENE)
    assert busy.status_code == 409 and busy.json()["detail"]["error"] == "gpu_busy"


@needs_ffmpeg
def test_outdated_or_foreign_blockout_is_rejected(
    api_client, conn: Connection, shot_id, scene_id, make_shot, fake_blender
) -> None:
    _set_frames(conn, shot_id, 9)
    item = api_client.post(f"/api/shots/{shot_id}/blockouts", json=SCENE).json()
    _make_ready(api_client, conn, shot_id)
    _set_frames(conn, shot_id, 17)
    render = {"blockout_attempt_id": item["attempt_id"]}
    outdated = api_client.post(f"/api/shots/{shot_id}/render", json=render)
    assert outdated.status_code == 409
    assert outdated.json()["detail"]["error"] == "blockout_outdated"

    other = make_shot(scene_id=scene_id, sequence_no=2)
    _make_ready(api_client, conn, other)
    assert api_client.post(f"/api/shots/{other}/render", json=render).status_code == 404


@needs_ffmpeg
def test_edited_blend_becomes_new_blockout(
    api_client, conn: Connection, shot_id, fake_blender, monkeypatch
) -> None:
    _set_frames(conn, shot_id, 9)
    first = api_client.post(f"/api/shots/{shot_id}/blockouts", json=SCENE).json()
    base = f"/api/shots/{shot_id}/blockouts/{first['attempt_id']}"
    early = api_client.post(f"{base}/rerender")
    assert early.status_code == 409 and early.json()["detail"]["error"] == "blockout_not_opened"

    opened: list[Path] = []
    monkeypatch.setattr("app.blockout.open_window", lambda _, target: opened.append(target))
    assert api_client.post(f"{base}/open").status_code == 204
    copy = opened[0]
    assert copy.read_bytes() == b"BLENDER-original"
    copy.write_bytes(b"BLENDER-edited")
    # Повторное открытие не затирает правки.
    assert api_client.post(f"{base}/open").status_code == 204
    assert copy.read_bytes() == b"BLENDER-edited"

    second = api_client.post(f"{base}/rerender")
    assert second.status_code == 201, second.text
    assert second.json()["edited_in_blender"] is True
    assert second.json()["attempt_id"] != first["attempt_id"]


def test_missing_blender_and_bad_scene(api_client, shot_id, monkeypatch) -> None:
    monkeypatch.setattr("app.blockout.find_blender", lambda _: None)
    missing = api_client.post(f"/api/shots/{shot_id}/blockouts", json=SCENE)
    assert missing.status_code == 409
    assert missing.json()["detail"]["error"] == "blender_not_found"
    for patch in ({"width": 250}, {"width": 832, "height": 832}, {"script": "import os"}, {"objects": []}):
        bad = api_client.post(f"/api/shots/{shot_id}/blockouts", json={**SCENE, **patch})
        assert bad.status_code == 422, patch


REAL_BLENDER = find_blender(Path("/Applications/Blender.app/Contents/MacOS/Blender"))


@needs_ffmpeg
@pytest.mark.skipif(REAL_BLENDER is None, reason="Blender не установлен")
def test_real_blender_depth_is_brighter_when_closer(tmp_path: Path) -> None:
    from PIL import Image

    from app.blockout import render

    assert SCENE_SCRIPT.is_file()
    scene = BlockoutScene.model_validate(
        {
            **SCENE,
            "objects": [
                {"name": "near", "kind": "box", "keys": [{"position": [-0.8, -1, 0]}]},
                {"name": "far", "kind": "box", "keys": [{"position": [1.4, 3, 0]}]},
            ],
            "camera": {"keys": [{"position": [0, -5, 0.5], "look_at": [0, 0, 0.5]}]},
        }
    )
    result = render(REAL_BLENDER, tmp_path, width=256, height=256, frames=2, fps=24, scene=scene)
    assert result.blend.stat().st_size > 0
    assert result.info["near_m"] < result.info["far_m"]
    assert json.dumps(result.info)
    depth = Image.open(tmp_path / "frames" / "depth_0001.png").convert("L")
    row = [depth.getpixel((x, 128)) for x in range(256)]
    assert max(row[:128]) > max(row[140:]) > 0


def test_tilt_and_zombie_pose_validate() -> None:
    scene = BlockoutScene.model_validate(
        {
            **SCENE,
            "objects": [
                {"name": "gena", "kind": "figure", "pose": "zombie",
                 "keys": [{"position": [0, 0, 0], "turn": 90}, {"t": 1, "position": [0, 0, 0], "tilt": -9}]},
            ],
        }
    )
    keys = scene.objects[0].keys
    assert keys[0].tilt == 0.0 and keys[1].tilt == -9.0
    with pytest.raises(ValueError):
        BlockoutScene.model_validate(
            {**SCENE, "objects": [{"name": "x", "kind": "box", "keys": [{"position": [0, 0, 0], "tilt": 200}]}]}
        )


@needs_ffmpeg
@pytest.mark.skipif(REAL_BLENDER is None, reason="Blender не установлен")
def test_real_blender_tilt_lays_object_down(tmp_path: Path) -> None:
    from app.blockout import render

    def top_row(tilt: float) -> int:  # яркость глубины в точке над горизонтом
        from PIL import Image

        scene = BlockoutScene.model_validate(
            {
                **SCENE,
                "objects": [{"name": "pole", "kind": "box", "size": [0.1, 0.1, 2.0],
                             "keys": [{"position": [0, 0, 0], "tilt": tilt}]}],
                "camera": {"keys": [{"position": [4, 0, 1], "look_at": [0, 0, 1], "lens": 30}]},
            }
        )
        out = tmp_path / f"t{int(tilt)}"
        out.mkdir()
        render(REAL_BLENDER, out, width=256, height=256, frames=1, fps=24, scene=scene)
        depth = Image.open(out / "frames" / "depth_0001.png").convert("L")
        return depth.getpixel((128, 100))

    # Точка над горизонтом: стоящий шест её закрывает, положенный наклоном на землю — нет.
    assert top_row(0) > top_row(88)


def test_limbs_gait_and_attach_validate() -> None:
    base = {**SCENE, "objects": [
        {"name": "hero", "kind": "figure", "gait": "walk", "build": "stocky",
         "keys": [{"position": [0, 0, 0], "limbs": {"arm_r": 80, "knee_l": 30, "drop": 0.05}}]},
        {"name": "cup", "kind": "cylinder", "color": [1, 0.5, 0.2],
         "attach": {"to": "hero", "joint": "hand_r", "from_t": 0.2}, "keys": [{"position": [0, 0, 1]}]},
    ]}
    scene = BlockoutScene.model_validate(base)
    assert scene.objects[1].attach.joint == "hand_r"
    for bad in (
        {"limbs": {"tail": 10}},
        {"limbs": {"arm_r": 400}},
    ):
        broken = json.loads(json.dumps(base))
        broken["objects"][0]["keys"][0].update(bad)
        with pytest.raises(ValueError):
            BlockoutScene.model_validate(broken)
    orphan = json.loads(json.dumps(base))
    orphan["objects"][1]["attach"]["to"] = "nobody"
    with pytest.raises(ValueError):
        BlockoutScene.model_validate(orphan)


@pytest.mark.skipif(REAL_BLENDER is None, reason="Blender не установлен")
def test_real_blender_walk_moves_legs(tmp_path: Path) -> None:
    """С походкой ноги расходятся, а корпус там же, где у фигуры без походки."""
    from PIL import Image, ImageChops

    from app.blockout import render

    def frame(gait: str) -> Image.Image:
        scene = BlockoutScene.model_validate({
            **SCENE,
            "objects": [{"name": "hero", "kind": "figure", "gait": gait, "keys": [
                {"t": 0, "position": [-0.5, 0, 0], "turn": 90}, {"t": 1, "position": [0.5, 0, 0], "turn": 90}]}],
            "camera": {"keys": [{"position": [0, -5, 0.9], "look_at": [0, 0, 0.9], "lens": 35}]},
        })
        out = tmp_path / gait
        out.mkdir()
        render(REAL_BLENDER, out, width=256, height=256, frames=9, fps=24, scene=scene)
        return Image.open(out / "frames" / "depth_0004.png").convert("L")

    walk, still = frame("walk"), frame("none")
    diff = ImageChops.difference(walk, still)
    legs = diff.crop((0, 140, 256, 220)).getbbox()
    head = diff.crop((0, 30, 256, 95)).getbbox()  # руки тоже машут, их не берём
    assert legs is not None and head is None


@needs_ffmpeg
@pytest.mark.skipif(REAL_BLENDER is None, reason="Blender не установлен")
def test_real_blender_library_walk_plants_feet(tmp_path: Path) -> None:
    """§4.39: шаги из библиотеки идут по пройденному пути — опорная стопа стоит на месте."""
    from app.blockout import MOTION_ROOT, render
    from app.motion_library import installed, sources

    ual = next(item for item in sources() if item["id"] == "quaternius_ual1")
    if not installed(ual, MOTION_ROOT):
        pytest.skip("набор Quaternius не скачан")
    scene = BlockoutScene.model_validate({
        **SCENE,
        "objects": [
            {"name": "hero", "kind": "figure", "motion": {"clip": "quaternius_ual1/Walk_Loop"}, "keys": [
                {"t": 0, "position": [-0.8, 0, 0], "turn": 90}, {"t": 1, "position": [0.8, 0, 0], "turn": 90}]},
            {"name": "cup", "kind": "cylinder", "size": [0.1, 0.1, 0.2],
             "attach": {"to": "hero", "joint": "hand_r"}, "keys": [{"position": [0, 0, 1]}]},
        ],
        "camera": {"keys": [{"position": [0, -5, 0.9], "look_at": [0, 0, 0.9], "lens": 35}]},
    })
    result = render(REAL_BLENDER, tmp_path, width=256, height=256, frames=25, fps=24, scene=scene)
    assert result.info["motion_sources"] == [{"source": "quaternius_ual1", "license": "CC0 1.0"}]
    (figure,) = json.loads(result.joints.read_text("utf-8"))["figures"]
    assert figure["name"] == "hero" and len(figure["joints"]) == 12
    ankles = [[point[0] for point in figure["joints"][f"ankle_{side}"]] for side in "lr"]
    hips = [point[0] for point in figure["joints"]["hip_l"]]
    assert hips[-1] - hips[0] > 0.2
    # В середине пути корпус едет, а опорная стопа почти стоит.
    slips = [min(abs(foot[i + 1] - foot[i]) for foot in ankles) for i in range(8, 16)]
    moves = [abs(hips[i + 1] - hips[i]) for i in range(8, 16)]
    assert sum(slips) < 0.35 * sum(moves)


@needs_ffmpeg
@pytest.mark.skipif(REAL_BLENDER is None, reason="Blender не установлен")
def test_real_blender_animals_walk_and_fly(tmp_path: Path) -> None:
    """§4.40: кошка идёт без скольжения лап, голубь летит; суставы для сверки есть только у кошки."""
    from app.blockout import MOTION_ROOT, render
    from app.motion_library import MotionError, resolve

    cat, pigeon = "quaternius_animals2/cat/Walking", "pigeon_mujtaba/pigeon/flap-wings-animation"
    try:
        resolve(cat, MOTION_ROOT), resolve(pigeon, MOTION_ROOT)
    except MotionError:
        pytest.skip("наборы зверей не скачаны")
    scene = BlockoutScene.model_validate({
        **SCENE,
        "objects": [
            {"name": "cat", "kind": "figure", "height": 0.25, "motion": {"clip": cat}, "keys": [
                {"t": 0, "position": [-0.3, 0, 0], "turn": 90}, {"t": 1, "position": [0.3, 0, 0], "turn": 90}]},
            {"name": "pigeon", "kind": "figure", "height": 0.33, "motion": {"clip": pigeon},
             "keys": [{"position": [0, 0.3, 0.6], "turn": 90}]},
        ],
        "camera": {"keys": [{"position": [0, -2, 0.4], "look_at": [0, 0, 0.3], "lens": 35}]},
    })
    result = render(REAL_BLENDER, tmp_path, width=256, height=256, frames=25, fps=24, scene=scene)
    (figure,) = json.loads(result.joints.read_text("utf-8"))["figures"]
    assert (figure["name"], figure["kind"], len(figure["joints"])) == ("cat", "animal", 12)
    paws = [track for joint, track in figure["joints"].items() if "paw" in joint]
    body = [point[0] for point in figure["joints"]["front_elbow_l"]]
    slips = [min(abs(paw[i + 1][0] - paw[i][0]) for paw in paws) for i in range(24)]
    assert body[-1] - body[0] > 0.2
    assert sum(slips) < 0.35 * (body[-1] - body[0])
    # Кошка идёт мордой вперёд: передние лапы правее задних.
    front, back = (figure["joints"][f"{end}_elbow_l"][12][0] for end in ("front", "back"))
    assert front > back


def test_hand_props_do_not_fit_animals(tmp_path: Path) -> None:
    from app.blockout import BlockoutError, _scene_json
    from app.motion_library import sources

    pack = next(item for item in sources() if item["id"] == "quaternius_animals2")
    model = tmp_path / pack["folder"] / pack["models"]["cat"]["file"]
    model.parent.mkdir(parents=True)
    model.write_bytes(b"blend")
    cat = {"name": "cat", "kind": "figure", "motion": {"clip": "quaternius_animals2/cat/Idle"},
           "keys": [{"position": [0, 0, 0]}]}

    def scene(joint: str) -> BlockoutScene:
        hat = {"name": "hat", "kind": "box", "attach": {"to": "cat", "joint": joint}, "keys": [{"position": [0, 0, 0]}]}
        return BlockoutScene.model_validate({**SCENE, "objects": [cat, hat]})

    assert "Cat.blend" in _scene_json(scene("head"), 9, 24, tmp_path)[0]
    with pytest.raises(BlockoutError, match="только на head или body"):
        _scene_json(scene("hand_r"), 9, 24, tmp_path)


def test_library_motion_validates() -> None:
    hero = {"name": "hero", "kind": "figure", "motion": {"clip": "quaternius_ual1/Walk_Loop"},
            "keys": [{"position": [0, 0, 0]}]}
    assert BlockoutScene.model_validate({**SCENE, "objects": [hero]}).objects[0].motion.speed == 1.0
    for patch in ({"gait": "walk"}, {"kind": "box"}, {"keys": [{"position": [0, 0, 0], "limbs": {"head": 5}}]}):
        with pytest.raises(ValueError):
            BlockoutScene.model_validate({**SCENE, "objects": [{**hero, **patch}]})


def test_missing_motion_is_reported(api_client, conn: Connection, shot_id, fake_blender, tmp_path) -> None:
    app = api_client.app
    app.state.settings = app.state.settings.model_copy(update={"motion_library_root": tmp_path / "none"})
    hero = {"name": "hero", "kind": "figure", "motion": {"clip": "quaternius_ual1/Walk_Loop"},
            "keys": [{"position": [0, 0, 0]}]}
    response = api_client.post(f"/api/shots/{shot_id}/blockouts", json={**SCENE, "objects": [hero]})
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "motion_unavailable"
