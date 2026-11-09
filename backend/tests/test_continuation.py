"""WP-VIDEO-CONTINUATION-02: импорт видео шота, кадр-референс, метрики стыка.

Рендеров нет: все проверки — ffprobe/ffmpeg над короткими синтетическими MP4
и API в изолированной тестовой БД.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import Connection, text

from app.api.deps import get_settings
from app.config import Settings
from app.continuation import (
    ContinuationError,
    compare_images,
    extract_frame,
    probe_video,
    sample_frames,
)
from app.storage import BlobStore


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        pytest.skip("ffmpeg не установлен")
    return path


def _make_mp4(
    target: Path,
    *,
    duration: float = 2.0,
    size: str = "64x64",
    fps: int = 24,
    source: str = "testsrc2",
    vfr: bool = False,
) -> bytes:
    command = [
        _ffmpeg(),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"{source}=size={size}:rate={fps}:duration={duration}",
    ]
    if vfr:
        # Неравномерные интервалы между кадрами: настоящий VFR-таймлайн.
        command += [
            "-vf",
            "select=lt(n\\,5)+gte(n\\,5)*not(mod(n\\,3))",
            "-fps_mode",
            "vfr",
        ]
    command += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "ultrafast",
        "-movflags",
        "+faststart",
        str(target),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return target.read_bytes()


def _make_mp4_black_first_frame(target: Path) -> bytes:
    """Один чёрный кадр и белые после него: видно, какой кадр взят первым."""

    command = [
        _ffmpeg(),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=black:size=64x64:rate=24:duration=0.041667",
        "-f",
        "lavfi",
        "-i",
        "color=white:size=64x64:rate=24:duration=1.958333",
        "-filter_complex",
        "[0:v][1:v]concat=n=2:v=1:a=0",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "ultrafast",
        "-movflags",
        "+faststart",
        str(target),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return target.read_bytes()


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


def _upload_source(client, shot_id, data: bytes, *, headers=None):
    return client.post(
        f"/api/shots/{shot_id}/continuation-source",
        content=data,
        headers={"Content-Type": "video/mp4", **(headers or {})},
    )


def _metadata(conn: Connection, table: str, row_id: str) -> dict:
    raw = conn.execute(
        text(f"SELECT metadata FROM {table} WHERE id = :id"), {"id": row_id}
    ).scalar_one()
    return raw if isinstance(raw, dict) else json.loads(raw)


# --- unit: ffprobe/ffmpeg -------------------------------------------------


def test_probe_video_reads_real_container(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    _make_mp4(source, duration=2.0)

    details = probe_video(source)

    assert details.width == 64
    assert details.height == 64
    assert details.duration_s == pytest.approx(2.0, abs=0.15)
    assert details.fps == pytest.approx(24.0, abs=0.1)
    assert details.codec == "h264"
    assert details.has_audio is False
    # 64x64 кратно 64, кадров больше 25 → extend-совместимо.
    assert details.extend_compatible is True


def test_probe_video_rejects_non_video(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")

    with pytest.raises(ContinuationError) as excinfo:
        probe_video(broken)
    assert excinfo.value.code in {"ffprobe_failed", "invalid_video"}


def test_extract_first_last_and_time_frame(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    _make_mp4(source, duration=2.0)

    files = {}
    for position, time_s in (("first", None), ("last", None), ("time_s", 1.0)):
        target = tmp_path / f"{position}.png"
        extract_frame(source, target, position=position, time_s=time_s)
        with Image.open(target) as image:
            assert image.format == "PNG"
            assert image.size == (64, 64)
        files[position] = target.read_bytes()

    assert files["first"] != files["last"]
    assert files["time_s"] != files["first"]


def test_extract_frame_rejects_bad_time(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    _make_mp4(source, duration=2.0)

    with pytest.raises(ContinuationError) as excinfo:
        extract_frame(source, tmp_path / "x.png", position="time_s", time_s=-1.0)
    assert excinfo.value.code == "invalid_frame_time"

    with pytest.raises(ContinuationError) as excinfo:
        extract_frame(source, tmp_path / "x.png", position="middle")
    assert excinfo.value.code == "invalid_position"


def test_compare_images_and_baseline_sampling(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    _make_mp4(source, duration=2.0)

    first = tmp_path / "first.png"
    last = tmp_path / "last.png"
    extract_frame(source, first, position="first")
    extract_frame(source, last, position="last")

    same = compare_images(first, first)
    assert same.ssim == pytest.approx(1.0)
    assert same.mean_abs_diff == 0.0
    assert same.changed_ratio == 0.0

    different = compare_images(first, last)
    assert different.ssim < 1.0
    assert different.mean_abs_diff > 0.0

    frames = sample_frames(source, tmp_path / "frames", count=6, duration_s=2.0)
    assert len(frames) == 6
    with pytest.raises(ContinuationError):
        sample_frames(source, tmp_path / "single", count=1, duration_s=2.0)


def test_sample_frames_starts_with_frame_zero(tmp_path: Path) -> None:
    """Первый сэмпл — input frame 0, а не кадр 3, с которого начинает `fps`."""

    source = tmp_path / "clip.mp4"
    _make_mp4_black_first_frame(source)

    frames = sample_frames(source, tmp_path / "frames", count=6, duration_s=2.0)
    assert len(frames) == 6

    exact_first = tmp_path / "exact_first.png"
    exact_third = tmp_path / "exact_third.png"
    extract_frame(source, exact_first, position="first")
    extract_frame(source, exact_third, position="time_s", time_s=3 / 24)

    assert compare_images(frames[0], exact_first).ssim > 0.99
    assert compare_images(frames[0], exact_third).mean_abs_diff > 0.5


def test_probe_video_and_last_frame_handle_vfr(tmp_path: Path) -> None:
    source = tmp_path / "vfr.mp4"
    _make_mp4(source, duration=2.0, vfr=True)

    details = probe_video(source)
    assert details.duration_s == pytest.approx(2.0, abs=0.3)
    assert details.width == 64

    target = tmp_path / "vfr_last.png"
    extract_frame(source, target, position="last")
    with Image.open(target) as image:
        assert image.size == (64, 64)


# --- API: импорт исходника ------------------------------------------------


def test_upload_source_is_immutable_and_idempotent(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    scene_id,
    make_shot,
    tmp_path: Path,
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")
    digest = hashlib.sha256(data).hexdigest()

    response = _upload_source(
        api_client, shot_id, data, headers={"X-Original-Name": "../take one.mp4"}
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["sha256"] == digest
    assert payload["mime_type"] == "video/mp4"
    assert payload["bytes"] == len(data)
    assert payload["width"] == 64
    assert payload["height"] == 64
    assert payload["duration_s"] == pytest.approx(2.0, abs=0.15)
    assert payload["frame_count"] == 48
    assert payload["extend_compatible"] is True
    assert payload["warnings"] == []
    # Имя файла очищено от пути.
    assert payload["original_name"] == "take one.mp4"
    assert payload["shot_id"] == str(shot_id)

    # Оригинал отдаётся байт-в-байт (`/api/artifacts/{id}/content` берёт
    # отдельную сессию и не видит незакоммиченную строку теста — проверяем blob).
    storage_key = conn.execute(
        text("SELECT storage_key FROM artifacts WHERE id = :id"),
        {"id": payload["artifact_id"]},
    ).scalar_one()
    assert BlobStore(tmp_path / "storage").resolve(storage_key).read_bytes() == data

    metadata = _metadata(conn, "artifacts", payload["artifact_id"])
    assert metadata["project_id"] == str(project_id)
    assert metadata["shot_id"] == str(shot_id)
    assert metadata["role"] == "continuation_source"
    assert metadata["probe"]["frame_count"] == 48

    # Повторная загрузка того же файла к тому же шоту — 200 и тот же артефакт.
    again = _upload_source(api_client, shot_id, data)
    assert again.status_code == 200
    assert again.json()["artifact_id"] == payload["artifact_id"]

    # Другой шот того же проекта: новый артефакт на тот же blob.
    other_shot = make_shot(scene_id=scene_id, sequence_no=2)
    other = _upload_source(api_client, other_shot, data)
    assert other.status_code == 201
    assert other.json()["artifact_id"] != payload["artifact_id"]
    rows = conn.execute(
        text("SELECT storage_key FROM artifacts WHERE id IN (:a, :b)"),
        {"a": payload["artifact_id"], "b": other.json()["artifact_id"]},
    ).all()
    assert rows[0][0] == rows[1][0]


def test_upload_source_rejects_invalid_input(
    api_client, shot_id, tmp_path: Path
) -> None:
    wrong_mime = api_client.post(
        f"/api/shots/{shot_id}/continuation-source",
        content=_png(),
        headers={"Content-Type": "image/png"},
    )
    assert wrong_mime.status_code == 422
    assert wrong_mime.json()["detail"]["error"] == "unsupported_video_type"

    corrupt = _upload_source(api_client, shot_id, b"\x00" * 4096)
    assert corrupt.status_code == 422
    assert corrupt.json()["detail"]["error"] == "invalid_mp4"

    empty = _upload_source(api_client, shot_id, b"")
    assert empty.status_code == 422
    assert empty.json()["detail"] == {"error": "empty_body"}

    data = _make_mp4(tmp_path / "clip.mp4")
    mismatch = _upload_source(
        api_client, shot_id, data, headers={"X-Content-SHA256": "0" * 64}
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["detail"]["error"] == "sha256_mismatch"

    short = _upload_source(api_client, shot_id, _make_mp4(tmp_path / "short.mp4", duration=0.25))
    assert short.status_code == 422
    assert short.json()["detail"]["error"] == "video_too_short"

    assert _upload_source(api_client, uuid.uuid4(), data).status_code == 404
    assert api_client.get(f"/api/shots/{shot_id}/continuation").json() == {
        "sources": [],
        "frames": [],
    }


def test_upload_source_enforces_duration_and_size_limits(
    api_client, shot_id, tmp_path: Path
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")

    api_client.app.dependency_overrides[get_settings] = lambda: Settings(
        storage_root=tmp_path / "storage", continuation_max_duration_s=1.0
    )
    try:
        too_long = _upload_source(api_client, shot_id, data)
    finally:
        api_client.app.dependency_overrides.pop(get_settings, None)
    assert too_long.status_code == 422
    assert too_long.json()["detail"]["error"] == "video_too_long"

    api_client.app.dependency_overrides[get_settings] = lambda: Settings(
        storage_root=tmp_path / "storage", continuation_video_max_bytes=1024
    )
    try:
        too_big = _upload_source(api_client, shot_id, data)
    finally:
        api_client.app.dependency_overrides.pop(get_settings, None)
    assert too_big.status_code == 413


# --- API: извлечение кадра ------------------------------------------------


def test_extract_frame_creates_reference_and_link(
    api_client, conn: Connection, shot_id, tmp_path: Path
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")
    source = _upload_source(api_client, shot_id, data).json()
    before = hashlib.sha256(
        BlobStore(tmp_path / "storage")
        .resolve(
            conn.execute(
                text("SELECT storage_key FROM artifacts WHERE id = :id"),
                {"id": source["artifact_id"]},
            ).scalar_one()
        )
        .read_bytes()
    ).hexdigest()

    response = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    )
    assert response.status_code == 201, response.text
    frame = response.json()
    assert frame["mime_type"] == "image/png"
    assert frame["width"] == 64
    assert frame["height"] == 64
    assert frame["status"] == "draft"
    assert frame["role"] == "continuation_frame"
    assert frame["position"] == "last"
    assert frame["time_s"] is None
    assert frame["source_artifact_id"] == source["artifact_id"]
    assert frame["source_sha256"] == source["sha256"]

    content = api_client.get(frame["content_url"])
    assert content.status_code == 200
    assert content.content[:8] == b"\x89PNG\r\n\x1a\n"

    metadata = _metadata(conn, "reference_assets", frame["reference_asset_id"])
    assert metadata["shot_id"] == str(shot_id)
    assert metadata["source"] == "video_frame"
    assert metadata["source_sha256"] == source["sha256"]

    purpose = conn.execute(
        text(
            "SELECT purpose FROM shot_references"
            " WHERE shot_id = :shot AND reference_asset_id = :asset"
        ),
        {"shot": shot_id, "asset": frame["reference_asset_id"]},
    ).scalar_one()
    assert purpose == "other"

    # Исходный MP4 не изменился.
    after = hashlib.sha256(
        BlobStore(tmp_path / "storage")
        .resolve(
            conn.execute(
                text("SELECT storage_key FROM artifacts WHERE id = :id"),
                {"id": source["artifact_id"]},
            ).scalar_one()
        )
        .read_bytes()
    ).hexdigest()
    assert after == before == source["sha256"]

    # Повторный запрос кадра идемпотентен.
    again = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    )
    assert again.status_code == 200
    assert again.json()["reference_asset_id"] == frame["reference_asset_id"]


def test_extract_frame_positions_and_validation(
    api_client, shot_id, tmp_path: Path
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")
    source = _upload_source(api_client, shot_id, data).json()

    first = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "first"}
    )
    assert first.status_code == 201
    timed = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames",
        json={"position": "time_s", "time_s": 1.0},
    )
    assert timed.status_code == 201
    assert timed.json()["time_s"] == 1.0
    assert timed.json()["reference_asset_id"] != first.json()["reference_asset_id"]

    missing_time = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "time_s"}
    )
    assert missing_time.status_code == 422
    assert missing_time.json()["detail"]["error"] == "invalid_frame_time"

    for value in (-0.5, 2.5):
        invalid = api_client.post(
            f"/api/artifacts/{source['artifact_id']}/frames",
            json={"position": "time_s", "time_s": value},
        )
        assert invalid.status_code == 422
        assert invalid.json()["detail"]["error"] == "invalid_frame_time"

    unknown = api_client.post(
        f"/api/artifacts/{uuid.uuid4()}/frames", json={"position": "last"}
    )
    assert unknown.status_code == 404

    listed = api_client.get(f"/api/shots/{shot_id}/continuation").json()
    assert [item["reference_asset_id"] for item in listed["frames"]] != []
    assert listed["sources"][0]["artifact_id"] == source["artifact_id"]


def _insert_artifact(
    conn: Connection,
    *,
    kind: str,
    blob,
    mime_type: str,
    metadata: dict | None = None,
) -> uuid.UUID:
    value = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, source, kind, storage_key, sha256, bytes, mime_type, metadata)"
            " VALUES (:id, 'upload', :kind, :storage_key, :sha256, :bytes, :mime_type,"
            "  CAST(:metadata AS jsonb))"
        ),
        {
            "id": value,
            "kind": kind,
            "storage_key": blob.storage_key,
            "sha256": blob.sha256,
            "bytes": blob.size,
            "mime_type": mime_type,
            "metadata": json.dumps(metadata or {}),
        },
    )
    return value


def test_extract_frame_rejects_non_video_and_unscoped_artifact(
    api_client, conn: Connection, tmp_path: Path
) -> None:
    store = BlobStore(tmp_path / "storage")
    image_id = _insert_artifact(
        conn,
        kind="reference_sheet",
        blob=store.put_bytes(_png(), suffix=".png"),
        mime_type="image/png",
    )
    not_video = api_client.post(
        f"/api/artifacts/{image_id}/frames", json={"position": "last"}
    )
    assert not_video.status_code == 409

    data = _make_mp4(tmp_path / "clip.mp4")
    unscoped_id = _insert_artifact(
        conn,
        kind="continuation_source",
        blob=store.put_bytes(data, suffix=".mp4"),
        mime_type="video/mp4",
    )
    no_shot = api_client.post(
        f"/api/artifacts/{unscoped_id}/frames", json={"position": "last"}
    )
    assert no_shot.status_code == 409
    assert no_shot.json()["detail"]["error"] == "artifact_has_no_shot"


def test_extract_frame_detects_missing_or_tampered_content(
    api_client, conn: Connection, shot_id, tmp_path: Path
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")
    source = _upload_source(api_client, shot_id, data).json()
    storage_key = conn.execute(
        text("SELECT storage_key FROM artifacts WHERE id = :id"),
        {"id": source["artifact_id"]},
    ).scalar_one()
    path = BlobStore(tmp_path / "storage").resolve(storage_key)

    path.write_bytes(b"tampered")
    tampered = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    )
    assert tampered.status_code == 409
    assert "sha256" in tampered.json()["detail"]

    path.unlink()
    missing = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    )
    assert missing.status_code == 409


# --- API: связь с шотами и провенанс -------------------------------------


def test_continuation_keyframe_and_render_provenance(
    api_client, conn: Connection, shot_id, tmp_path: Path
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")
    source = _upload_source(api_client, shot_id, data).json()
    frame = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    ).json()

    conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt)"
            " VALUES (:shot_id, 'motion', 1, 'the cat walks on')"
        ),
        {"shot_id": shot_id},
    )
    approved = api_client.post(
        f"/api/reference-assets/{frame['reference_asset_id']}/approve"
    )
    assert approved.status_code == 200
    approved_at = approved.json()["approved_at"]

    assert api_client.post(f"/api/shots/{shot_id}/render").status_code == 409

    keyframe = api_client.post(
        f"/api/shots/{shot_id}/keyframe",
        json={"reference_asset_id": frame["reference_asset_id"]},
    )
    assert keyframe.status_code == 201, keyframe.text
    keyframe_payload = keyframe.json()

    attempt = conn.execute(
        text(
            "SELECT input_artifact_ids, parameters FROM render_attempts"
            " WHERE id = :id"
        ),
        {"id": keyframe_payload["attempt_id"]},
    ).one()
    input_ids, parameters = attempt
    if isinstance(parameters, str):
        parameters = json.loads(parameters)
    assert isinstance(input_ids, list)
    assert source["artifact_id"] in input_ids
    continuation = parameters["continuation"]
    assert continuation["source_artifact_id"] == source["artifact_id"]
    assert continuation["source_sha256"] == source["sha256"]
    assert continuation["frame_reference_id"] == frame["reference_asset_id"]
    assert continuation["position"] == "last"
    assert continuation["source_shot_id"] == str(shot_id)
    assert continuation["prompt_revision_version"] == 1
    assert parameters["source"] == "continuation_frame"

    promoted = api_client.post(
        f"/api/shots/{shot_id}/attempts/{keyframe_payload['attempt_id']}/promote-keyframe"
    )
    assert promoted.status_code == 200

    # UI различает видео-keyframe по `render_parameters.source` (WP-02A).
    detail = api_client.get(f"/api/shots/{shot_id}").json()
    keyframe_attempt = next(
        item for item in detail["attempts"] if item["id"] == keyframe_payload["attempt_id"]
    )
    assert keyframe_attempt["kind"] == "keyframe"
    assert keyframe_attempt["render_parameters"]["source"] == "continuation_frame"

    queued = api_client.post(f"/api/shots/{shot_id}/render")
    assert queued.status_code == 202
    job_id = queued.json()["job_id"]
    job = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": job_id}
    ).scalar_one()
    if isinstance(job, str):
        job = json.loads(job)
    assert job["continuation"]["source_artifact_id"] == source["artifact_id"]

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "continuation-test", "lease_seconds": 30},
        headers={"X-Worker-Token": api_client.app.state.settings.worker_token},
    )
    assert claimed.status_code == 200, claimed.text
    body = claimed.json()
    assert body["job_id"] == job_id
    assert body["inputs"]["continuation"]["source_artifact_id"] == source["artifact_id"]
    assert body["inputs"]["start_image"]["artifact_id"] == keyframe_payload["artifact_id"]

    video_attempt = conn.execute(
        text(
            "SELECT input_artifact_ids, parameters FROM render_attempts"
            " WHERE job_id = :id"
        ),
        {"id": job_id},
    ).one()
    video_inputs, video_parameters = video_attempt
    if isinstance(video_parameters, str):
        video_parameters = json.loads(video_parameters)
    assert source["artifact_id"] in video_inputs
    assert keyframe_payload["artifact_id"] in video_inputs
    assert video_parameters["continuation"]["source_sha256"] == source["sha256"]

    # Approved-референс не перезаписан.
    approved_row = api_client.get(
        f"/api/reference-assets/{frame['reference_asset_id']}"
    ).json()
    assert approved_row["status"] == "approved"
    assert approved_row["approved_at"] == approved_at
    assert approved_row["sha256"] == frame["sha256"]


def test_foreign_project_source_cannot_be_used_for_keyframe(
    api_client,
    conn: Connection,
    project_id,
    second_project_id,
    make_scene,
    make_shot,
    make_png_reference,
    tmp_path: Path,
) -> None:
    foreign_scene = make_scene(project_id=second_project_id)
    foreign_shot = make_shot(scene_id=foreign_scene)
    data = _make_mp4(tmp_path / "clip.mp4")
    foreign_source = _upload_source(api_client, foreign_shot, data).json()
    foreign_frame = api_client.post(
        f"/api/artifacts/{foreign_source['artifact_id']}/frames",
        json={"position": "last"},
    ).json()
    api_client.post(f"/api/reference-assets/{foreign_frame['reference_asset_id']}/approve")

    scene = make_scene(project_id=project_id)
    local_shot = make_shot(scene_id=scene)
    # Кадр чужого проекта не виден шоту текущего проекта.
    assert (
        api_client.post(
            f"/api/shots/{local_shot}/keyframe",
            json={"reference_asset_id": foreign_frame["reference_asset_id"]},
        ).status_code
        == 404
    )

    # Подделанная связь «кадр → чужой исходник» отклоняется ключевым кадром.
    forged = make_png_reference(project_id=project_id, status="draft")
    conn.execute(
        text(
            "UPDATE reference_assets"
            " SET role = 'continuation_frame',"
            "     metadata = CAST(:metadata AS jsonb)"
            " WHERE id = :id"
        ),
        {
            "id": forged,
            "metadata": json.dumps(
                {
                    "source_artifact_id": foreign_source["artifact_id"],
                    "position": "last",
                }
            ),
        },
    )
    assert (
        api_client.post(f"/api/reference-assets/{forged}/approve").status_code == 200
    )
    mismatch = api_client.post(
        f"/api/shots/{local_shot}/keyframe",
        json={"reference_asset_id": str(forged)},
    )
    assert mismatch.status_code == 409


# --- API: метрики непрерывности ------------------------------------------


def test_continuity_requires_source_and_reports_awaiting_render(
    api_client, shot_id, tmp_path: Path
) -> None:
    assert api_client.get(f"/api/shots/{shot_id}/continuity").status_code == 409

    data = _make_mp4(tmp_path / "clip.mp4")
    _upload_source(api_client, shot_id, data)

    response = api_client.get(f"/api/shots/{shot_id}/continuity")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "awaiting_render"
    assert body["diagnostic"] is True
    assert body["seam"] is None
    assert body["baseline"] is None
    assert body["jump_ratio"] is None
    assert any("после рендера" in note for note in body["notes"])


def test_continuity_metrics_on_finished_attempt(
    api_client, conn: Connection, shot_id, tmp_path: Path
) -> None:
    data = _make_mp4(tmp_path / "clip.mp4")
    _upload_source(api_client, shot_id, data)

    video = _make_mp4(tmp_path / "attempt.mp4")
    store = BlobStore(tmp_path / "storage")
    blob = store.put_bytes(video, suffix=".mp4")
    job_id = uuid.uuid4()
    attempt_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status)"
            " VALUES (:id, 'render_video', :shot_id, 'completed')"
        ),
        {"id": job_id, "shot_id": shot_id},
    )
    conn.execute(
        text(
            "INSERT INTO render_attempts (id, shot_id, job_id, kind, status)"
            " VALUES (:id, :shot_id, :job_id, 'video', 'completed')"
        ),
        {"id": attempt_id, "shot_id": shot_id, "job_id": job_id},
    )
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (attempt_id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:attempt_id, 'attempt', 'video', :storage_key, :sha256,"
            "  :bytes, 'video/mp4')"
        ),
        {
            "attempt_id": attempt_id,
            "storage_key": blob.storage_key,
            "sha256": blob.sha256,
            "bytes": blob.size,
        },
    )

    response = api_client.get(f"/api/shots/{shot_id}/continuity")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["attempt_id"] == str(attempt_id)
    assert body["diagnostic"] is True
    assert 0.0 <= body["seam"]["ssim"] <= 1.0
    assert body["seam"]["mean_abs_diff"] >= 0.0
    assert body["baseline"]["samples"] >= 2
    assert body["baseline"]["ssim_min"] <= body["baseline"]["ssim_mean"]
    assert body["jump_ratio"] is not None and body["jump_ratio"] >= 0

    missing = api_client.get(
        f"/api/shots/{shot_id}/continuity?attempt_id={uuid.uuid4()}"
    )
    assert missing.status_code == 404
