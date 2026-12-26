"""§4.39: сверка суставов черновика с суставами, найденными в видео."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from app import pose_check
from app.storage import BlobStore

BODY = {
    "shoulder_l": (0.55, 0.3), "shoulder_r": (0.45, 0.3), "hip_l": (0.53, 0.5),
    "hip_r": (0.47, 0.5), "ankle_l": (0.53, 0.8), "ankle_r": (0.47, 0.8),
}


def _blockout(frames: int = 8, *shifts: float) -> dict:
    return {"width": 400, "height": 800, "figures": [
        {"name": f"f{index}", "joints": {joint: [[x + shift, y]] * frames for joint, (x, y) in BODY.items()}}
        for index, shift in enumerate(shifts or (0.0,))
    ]}


def _detected(poses: list[float], frames: int = 8, confidence: float = 0.9) -> dict:
    found = [{joint: [x + shift, y, confidence] for joint, (x, y) in BODY.items()} for shift in poses]
    return {"frames": frames, "samples": [{"frame": f, "poses": found} for f in range(0, frames, 2)]}


def test_same_pose_is_close_and_shifted_differs() -> None:
    same = pose_check.compare(_blockout(), _detected([0.02]))
    assert same["status"] == "close" and same["figures"][0]["close_share"] == 1.0
    moved = pose_check.compare(_blockout(), _detected([0.35]))
    assert moved["status"] == "differs" and len(moved["figures"][0]["worst_frames"]) == 3


def test_each_pose_serves_one_figure() -> None:
    both = pose_check.compare(_blockout(8, -0.2, 0.2), _detected([0.2, -0.2]))
    assert [figure["status"] for figure in both["figures"]] == ["close", "close"]
    # Людей в черновике двое, в видео один: второй не должен «совпасть» с первым.
    lost = pose_check.compare(_blockout(8, -0.2, 0.2), _detected([0.2]))
    assert [figure["status"] for figure in lost["figures"]] == ["not_seen", "close"]
    assert lost["status"] == "not_seen"


def test_low_confidence_and_offscreen_are_ignored() -> None:
    assert pose_check.compare(_blockout(), _detected([0.0], confidence=0.1))["status"] == "not_seen"
    hidden = _blockout()
    hidden["figures"][0]["joints"] = {joint: [None] * 8 for joint in BODY}
    assert pose_check.compare(hidden, _detected([0.0]))["status"] == "no_reference"


def test_animals_are_checked_by_their_own_detector() -> None:
    draft = _blockout(8, -0.2, 0.2)
    assert pose_check.kinds(draft) == ["human"]  # черновики до §4.40 вид не писали
    draft["figures"][1]["kind"] = "animal"
    assert pose_check.kinds(draft) == ["animal", "human"]
    result = pose_check.compare_all(draft, {"human": _detected([-0.2]), "animal": _detected([0.2])})
    assert (result["status"], len(result["figures"])) == ("close", 2)
    # Человек на месте кошки кошкой не считается.
    result = pose_check.compare_all(draft, {"human": _detected([-0.2, 0.2]), "animal": _detected([])})
    assert result["status"] == "not_seen"


@pytest.fixture
def fake_helper(api_client, tmp_path: Path) -> Path:
    """Подставной помощник: отдаёт одну позу и запоминает, кого просили искать."""

    path = tmp_path / "mary-pose"
    path.write_text(
        f"#!{sys.executable}\nimport json, pathlib, sys\n"
        f"pathlib.Path({str(tmp_path / 'kind')!r}).write_text(sys.argv[1])\n"
        f"print({json.dumps(json.dumps(_detected([0.0])))})\n",
        "utf-8",
    )
    path.chmod(0o755)
    settings = api_client.app.state.settings
    api_client.app.state.settings = settings.model_copy(update={"pose_helper": path})
    yield path
    api_client.app.state.settings = settings


def _artifact(conn: Connection, store: BlobStore, tmp_path: Path, name: str, body: bytes, attempt=None) -> uuid.UUID:
    path = tmp_path / name
    path.write_bytes(body)
    blob, artifact = store.put_file(path, suffix=path.suffix), uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts (id, attempt_id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, :a, :source, 'video', :key, :sha, :size, 'video/mp4')"
        ),
        {"id": artifact, "a": attempt, "source": "attempt" if attempt else "upload",
         "key": blob.storage_key, "sha": blob.sha256, "size": blob.size},
    )
    return artifact


def _attempt(conn: Connection, shot_id, kind: str, version: str | None, parameters: dict) -> uuid.UUID:
    job, attempt = uuid.uuid4(), uuid.uuid4()
    conn.execute(
        text("INSERT INTO jobs (id, kind, shot_id, status) VALUES (:j, 'render_video', :s, 'completed')"),
        {"j": job, "s": shot_id},
    )
    conn.execute(
        text(
            "INSERT INTO render_attempts (id, shot_id, job_id, kind, status, workflow_version, parameters)"
            " VALUES (:a, :s, :j, :k, 'completed', :v, CAST(:p AS jsonb))"
        ),
        {"a": attempt, "s": shot_id, "j": job, "k": kind, "v": version, "p": json.dumps(parameters)},
    )
    return attempt


def _prompt(conn: Connection, shot_id, prompt: str) -> None:
    conn.execute(
        text("INSERT INTO prompt_revisions (shot_id, prompt_type, version, prompt) VALUES (:s, 'motion', 1, :p)"),
        {"s": shot_id, "p": prompt},
    )


def test_api_compares_render_with_blockout(api_client, conn: Connection, shot_id, fake_helper, tmp_path) -> None:
    store = BlobStore(api_client.app.state.settings.storage_root)
    joints = _artifact(conn, store, tmp_path, "j.json", json.dumps(_blockout()).encode())
    draft = _attempt(conn, shot_id, "postprocess", "blender-blockout-v1", {"joints_artifact_id": str(joints)})
    video = _attempt(conn, shot_id, "video", None, {"blockout_attempt_id": str(draft)})
    _artifact(conn, store, tmp_path, "v.mp4", b"video", video)
    response = api_client.post(f"/api/shots/{shot_id}/attempts/{video}/pose-check")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "close"
    assert (tmp_path / "kind").read_text() == "human"
    assert api_client.post(f"/api/shots/{shot_id}/attempts/{draft}/pose-check").status_code == 409


@pytest.mark.parametrize(
    ("prompt", "status", "kind"),
    [("кошка идёт", "no_reference", "animal"), ("голубь летит", "unsupported", None)],
)
def test_api_is_honest_without_reference(
    api_client, conn: Connection, shot_id, fake_helper, tmp_path, prompt, status, kind
) -> None:
    store = BlobStore(api_client.app.state.settings.storage_root)
    _prompt(conn, shot_id, prompt)
    video = _attempt(conn, shot_id, "video", None, {})
    _artifact(conn, store, tmp_path, "v.mp4", prompt.encode(), video)
    body = api_client.post(f"/api/shots/{shot_id}/attempts/{video}/pose-check").json()
    assert body["status"] == status
    asked = tmp_path / "kind"
    assert (asked.read_text() if asked.is_file() else None) == kind


def test_api_matches_shot_prompt(api_client, conn: Connection, shot_id, tmp_path) -> None:
    app = api_client.app
    app.state.settings = app.state.settings.model_copy(update={"motion_library_root": tmp_path})
    assert api_client.get(f"/api/shots/{shot_id}/motion-match").json() == []
    _prompt(conn, shot_id, "Кошка идёт к двери")
    (item,) = api_client.get(f"/api/shots/{shot_id}/motion-match").json()
    assert (item["species"], item["status"], item["clips"]) == ("cat", "not_installed", [])
    assert api_client.get("/api/motion-library").json()["clips"] == []
