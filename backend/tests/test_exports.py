"""WP-M2: сборка вертикального MP4 из видео-попыток (экспорт)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from app.storage import BlobStore

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="нужны ffmpeg и ffprobe")


def _render_clip(
    target: Path, *, color: str, duration_s: float, with_audio: bool
) -> Path:
    """Генерирует маленький валидный MP4 через ffmpeg (тестовый клип)."""

    command = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=64x64:d={duration_s}:r=24",
    ]
    if with_audio:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration_s}"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        command += ["-c:a", "aac", "-shortest"]
    command += [str(target)]
    subprocess.run(command, check=True, capture_output=True, timeout=120)
    return target


def _render_audio(target: Path, *, duration_s: float) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=330:duration={duration_s}",
            "-c:a",
            "aac",
            str(target),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return target


def _store_blob(tmp_path: Path, source: Path) -> tuple[str, str, int]:
    blob = BlobStore(tmp_path / "storage").put_file(source, suffix=".mp4")
    return blob.storage_key, blob.sha256, blob.size


def _video_attempt(
    conn: Connection,
    tmp_path: Path,
    shot_id: uuid.UUID,
    *,
    source: Path | None = None,
    kind: str = "video",
    status: str = "completed",
    with_artifact: bool = True,
) -> tuple[uuid.UUID, uuid.UUID | None]:
    """job + attempt (+artifact с настоящим MP4) прямыми INSERT."""

    job_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status)"
            " VALUES (:id, 'render_video', :shot, 'completed')"
        ),
        {"id": job_id, "shot": shot_id},
    )
    attempt_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO render_attempts (id, shot_id, job_id, kind, status, duration_s)"
            " VALUES (:id, :shot, :job, :kind, :status, 8.04)"
        ),
        {
            "id": attempt_id,
            "shot": shot_id,
            "job": job_id,
            "kind": kind,
            "status": status,
        },
    )
    artifact_id: uuid.UUID | None = None
    if with_artifact:
        assert source is not None
        storage_key, sha256, size = _store_blob(tmp_path, source)
        artifact_id = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO artifacts"
                " (id, attempt_id, source, kind, storage_key, sha256, bytes, mime_type)"
                " VALUES (:id, :attempt, 'attempt', 'video', :key, :sha, :size,"
                "  'video/mp4')"
            ),
            {
                "id": artifact_id,
                "attempt": attempt_id,
                "key": storage_key,
                "sha": sha256,
                "size": size,
            },
        )
    return attempt_id, artifact_id


def _audio_artifact(conn: Connection, tmp_path: Path, source: Path) -> uuid.UUID:
    storage_key, sha256, size = _store_blob(tmp_path, source)
    value = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, 'upload', 'audio', :key, :sha, :size, 'audio/mp4')"
        ),
        {"id": value, "key": storage_key, "sha": sha256, "size": size},
    )
    return value


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _probe_video(path: Path) -> dict[str, object]:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return json.loads(result.stdout)["streams"][0]


@needs_ffmpeg
def test_create_export_builds_1080x1920_and_keeps_sources(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    first = make_shot(scene_id=scene_id, sequence_no=1)
    second = make_shot(scene_id=scene_id, sequence_no=2)
    first_src = _render_clip(tmp_path / "a.mp4", color="red", duration_s=0.6, with_audio=True)
    second_src = _render_clip(
        tmp_path / "b.mp4", color="blue", duration_s=0.6, with_audio=False
    )
    first_attempt, first_artifact = _video_attempt(conn, tmp_path, first, source=first_src)
    second_attempt, second_artifact = _video_attempt(conn, tmp_path, second, source=second_src)
    first_sha, second_sha = _sha256(first_src), _sha256(second_src)

    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [
                {"shot_id": str(first), "attempt_id": str(first_attempt)},
                {
                    "shot_id": str(second),
                    "attempt_id": str(second_attempt),
                    "trim_end_s": 0.3,
                },
            ]
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["width"] == 1080
    assert payload["height"] == 1920
    assert payload["fps"] == 24
    assert payload["clip_count"] == 2
    assert payload["audio_artifact_id"] is None
    assert 0.6 < payload["duration_s"] < 1.4
    assert payload["content_url"] == f"/api/artifacts/{payload['artifact_id']}/content"

    # `/api/artifacts/{id}/content` берёт отдельную сессию и не видит строку
    # незакоммиченной транзакции теста — проверяем блоб прямо в storage.
    store = BlobStore(tmp_path / "storage")
    export_path = store.resolve(store.key_for(payload["sha256"], ".mp4"))
    assert _sha256(export_path) == payload["sha256"]
    assert export_path.stat().st_size == payload["bytes"]
    stream = _probe_video(export_path)
    assert stream["codec_name"] == "h264"
    assert (stream["width"], stream["height"]) == (1080, 1920)
    assert str(stream["r_frame_rate"]).startswith("24/")

    # Исходные блобы не изменились (DoD WP-M2).
    assert _sha256(first_src) == first_sha
    assert _sha256(second_src) == second_sha

    export_row = conn.execute(
        text("SELECT source, kind, metadata FROM artifacts WHERE id = :id"),
        {"id": uuid.UUID(payload["artifact_id"])},
    ).one()
    assert export_row.source == "export"
    assert export_row.kind == "export_video"
    metadata = export_row.metadata
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    assert metadata["project_id"] == str(project_id)
    assert metadata["width"] == 1080
    assert [clip["artifact_id"] for clip in metadata["clips"]] == [
        str(first_artifact),
        str(second_artifact),
    ]
    assert metadata["clips"][1]["trim_end_s"] == 0.3
    assert metadata["clips"][0]["sha256"] == first_sha
    assert metadata["audio_artifact_id"] is None

    listed = api_client.get(f"/api/projects/{project_id}/exports")
    assert listed.status_code == 200
    assert [item["artifact_id"] for item in listed.json()] == [payload["artifact_id"]]


@needs_ffmpeg
def test_external_audio_replaces_clip_sound(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    clip = _render_clip(tmp_path / "clip.mp4", color="green", duration_s=0.6, with_audio=True)
    attempt_id, _ = _video_attempt(conn, tmp_path, shot, source=clip)
    audio_path = _render_audio(tmp_path / "music.m4a", duration_s=3.0)
    audio_id = _audio_artifact(conn, tmp_path, audio_path)

    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [{"shot_id": str(shot), "attempt_id": str(attempt_id)}],
            "audio_artifact_id": str(audio_id),
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["audio_artifact_id"] == str(audio_id)
    # Длинная музыка обрезается по суммарной длине клипов.
    assert payload["duration_s"] < 1.2


def _insert_artifact(
    conn: Connection,
    *,
    source: str,
    kind: str,
    mime_type: str,
    attempt_id: uuid.UUID | None = None,
) -> uuid.UUID:
    value = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, attempt_id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, :attempt, :source, :kind, :key, :sha, 10, :mime)"
        ),
        {
            "id": value,
            "attempt": attempt_id,
            "source": source,
            "kind": kind,
            "key": f"blobs/{value.hex[:2]}/{value.hex}.bin",
            "sha": uuid.uuid4().hex + uuid.uuid4().hex,
            "mime": mime_type,
        },
    )
    return value


def test_export_guards(
    api_client,
    conn: Connection,
    tmp_path,
    make_shot,
    project_id,
    second_project_id,
    scene_id,
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    other_shot = make_shot(scene_id=scene_id, sequence_no=2)
    url = f"/api/projects/{project_id}/exports"

    assert (
        api_client.post(
            f"/api/projects/{uuid.uuid4()}/exports",
            json={"clips": [{"shot_id": str(shot), "attempt_id": str(uuid.uuid4())}]},
        ).status_code
        == 404
    )
    assert api_client.post(url, json={"clips": []}).status_code == 422
    assert (
        api_client.post(
            url,
            json={"clips": [{"shot_id": str(shot), "attempt_id": str(uuid.uuid4())}]},
        ).status_code
        == 404
    )

    keyframe_attempt, _ = _video_attempt(
        conn, tmp_path, shot, kind="keyframe", with_artifact=False
    )
    running_attempt, _ = _video_attempt(
        conn, tmp_path, shot, status="running", with_artifact=False
    )
    no_artifact_attempt, _ = _video_attempt(conn, tmp_path, shot, with_artifact=False)
    # Артефакт видео-попытки с неверным mime: файл не нужен, проверка идёт до ffmpeg.
    not_mp4_attempt, _ = _video_attempt(conn, tmp_path, shot, with_artifact=False)
    not_mp4_artifact = _insert_artifact(
        conn,
        source="attempt",
        kind="video",
        mime_type="image/png",
        attempt_id=not_mp4_attempt,
    )
    # Валидный клип для проверок аудио: mime MP4, до чтения файла дело не дойдёт.
    valid_attempt, _ = _video_attempt(conn, tmp_path, shot, with_artifact=False)
    _insert_artifact(
        conn,
        source="attempt",
        kind="video",
        mime_type="video/mp4",
        attempt_id=valid_attempt,
    )

    keyframe = api_client.post(
        url, json={"clips": [{"shot_id": str(shot), "attempt_id": str(keyframe_attempt)}]}
    )
    assert keyframe.status_code == 409
    assert "video" in keyframe.json()["detail"]

    running = api_client.post(
        url, json={"clips": [{"shot_id": str(shot), "attempt_id": str(running_attempt)}]}
    )
    assert running.status_code == 409
    assert "completed" in running.json()["detail"]

    missing = api_client.post(
        url, json={"clips": [{"shot_id": str(shot), "attempt_id": str(no_artifact_attempt)}]}
    )
    assert missing.status_code == 409
    assert "artifact" in missing.json()["detail"]

    not_mp4 = api_client.post(
        url, json={"clips": [{"shot_id": str(shot), "attempt_id": str(not_mp4_attempt)}]}
    )
    assert not_mp4.status_code == 409
    assert "MP4" in not_mp4.json()["detail"]

    # Попытка другого шота.
    foreign_attempt, _ = _video_attempt(conn, tmp_path, other_shot, with_artifact=False)
    crossed = api_client.post(
        url, json={"clips": [{"shot_id": str(shot), "attempt_id": str(foreign_attempt)}]}
    )
    assert crossed.status_code == 409
    assert "does not belong" in crossed.json()["detail"]

    # Чужой проект.
    other_project = api_client.post(
        f"/api/projects/{second_project_id}/exports",
        json={"clips": [{"shot_id": str(shot), "attempt_id": str(foreign_attempt)}]},
    )
    assert other_project.status_code == 409
    assert "another project" in other_project.json()["detail"]

    # Аудио: 404 для неизвестного и 409 для не-аудио артефакта.
    valid_clip = {"shot_id": str(shot), "attempt_id": str(valid_attempt)}
    assert (
        api_client.post(
            url,
            json={
                "clips": [valid_clip],
                "audio_artifact_id": str(_insert_artifact(
                    conn, source="attempt", kind="video", mime_type="image/png",
                    attempt_id=not_mp4_attempt,
                )),
            },
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            url,
            json={"clips": [valid_clip], "audio_artifact_id": str(uuid.uuid4())},
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            url,
            json={
                "clips": [valid_clip],
                "audio_artifact_id": str(
                    _insert_artifact(
                        conn, source="upload", kind="keyframe", mime_type="image/png"
                    )
                ),
            },
        ).status_code
        == 409
    )
    assert not_mp4_artifact is not None

    assert api_client.get(f"/api/projects/{uuid.uuid4()}/exports").status_code == 404


@needs_ffmpeg
def test_export_rejects_trim_out_of_range(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    clip = _render_clip(tmp_path / "clip.mp4", color="black", duration_s=0.6, with_audio=False)
    attempt_id, _ = _video_attempt(conn, tmp_path, shot, source=clip)

    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [
                {"shot_id": str(shot), "attempt_id": str(attempt_id), "trim_end_s": 5.0}
            ]
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "trim_out_of_range"

    # Экспорт не создан.
    listed = api_client.get(f"/api/projects/{project_id}/exports").json()
    assert listed == []


def test_second_export_while_one_runs_is_409(api_client, project_id) -> None:
    """Аудит 2026-12-07: повторное нажатие не запускает второй libx264 параллельно."""

    from app.api import exports as exports_api

    assert exports_api._EXPORT_LOCK.acquire(blocking=False)
    try:
        response = api_client.post(
            f"/api/projects/{project_id}/exports",
            json={"clips": [{"shot_id": str(uuid.uuid4()), "attempt_id": str(uuid.uuid4())}]},
        )
    finally:
        exports_api._EXPORT_LOCK.release()
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "export_in_progress"
    # После освобождения обычная валидация снова работает (404 — нет такого шота).
    again = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={"clips": [{"shot_id": str(uuid.uuid4()), "attempt_id": str(uuid.uuid4())}]},
    )
    assert again.status_code == 404


def test_assemble_runs_ffmpeg_with_lower_priority(monkeypatch, tmp_path) -> None:
    from app import assembly

    seen: list[list[str]] = []

    def fake_run(command, **kwargs):
        seen.append(command)
        return subprocess.CompletedProcess(command, 1, "", "stop here")

    monkeypatch.setattr(assembly.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(assembly.subprocess, "run", fake_run)
    clip = assembly.ClipSource(tmp_path / "a.mp4", False, 0.0, 1.0)
    with pytest.raises(assembly.AssemblyError) as error:
        assembly.assemble_export([clip], None, tmp_path / "out.mp4")
    assert error.value.code == "ffmpeg_failed"
    assert seen[0][:4] == ["/usr/bin/nice", "-n", str(assembly.EXPORT_NICE), "ffmpeg"]


def test_assemble_reports_missing_ffmpeg(monkeypatch, tmp_path) -> None:
    from app import assembly

    monkeypatch.setattr(assembly.shutil, "which", lambda name: None)
    clip = assembly.ClipSource(tmp_path / "a.mp4", False, 0.0, 1.0)
    with pytest.raises(assembly.AssemblyError) as error:
        assembly.assemble_export([clip], None, tmp_path / "out.mp4")
    assert error.value.code == "ffmpeg_missing"


# --- WP-CLIP-EXPORT-01: горизонтальный кадр, старт дорожки, лимит клипов ---


def test_build_command_landscape_frame_and_audio_offset(tmp_path) -> None:
    from app import assembly

    clip = assembly.ClipSource(
        path=tmp_path / "a.mp4", has_audio=False, trim_start_s=0.0, trim_end_s=2.0
    )
    command = assembly.build_command(
        [clip],
        tmp_path / "song.mp3",
        tmp_path / "out.mp4",
        width=1920,
        height=1080,
        audio_start_s=12.5,
    )
    graph = command[command.index("-filter_complex") + 1]
    assert "scale=1920:1080:force_original_aspect_ratio=decrease" in graph
    assert "pad=1920:1080:" in graph
    assert "[1:a]atrim=start=12.500,asetpts=PTS-STARTPTS," in graph
    assert "atrim=duration=2.000" in graph


def test_build_command_defaults_stay_vertical_without_offset(tmp_path) -> None:
    from app import assembly

    clip = assembly.ClipSource(
        path=tmp_path / "a.mp4", has_audio=False, trim_start_s=0.0, trim_end_s=1.0
    )
    graph_args = assembly.build_command([clip], tmp_path / "song.mp3", tmp_path / "o.mp4")
    graph = graph_args[graph_args.index("-filter_complex") + 1]
    assert "scale=1080:1920:" in graph
    assert "atrim=start=" not in graph.split("[1:a]")[1].split("aresample")[0]


def test_assemble_rejects_audio_offset_without_track(tmp_path) -> None:
    from app import assembly

    clip = assembly.ClipSource(
        path=tmp_path / "a.mp4", has_audio=False, trim_start_s=0.0, trim_end_s=1.0
    )
    with pytest.raises(assembly.AssemblyError) as error:
        assembly.assemble_export([clip], None, tmp_path / "o.mp4", audio_start_s=1.0)
    assert error.value.code == "invalid_audio_start"


def test_export_clip_limit_fits_a_song_clip() -> None:
    from app.api.exports import MAX_EXPORT_CLIPS

    assert MAX_EXPORT_CLIPS >= 100


@needs_ffmpeg
def test_landscape_export_with_song_offset(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    clip = _render_clip(tmp_path / "clip.mp4", color="green", duration_s=0.6, with_audio=True)
    attempt_id, _ = _video_attempt(conn, tmp_path, shot, source=clip)
    audio_path = _render_audio(tmp_path / "music.m4a", duration_s=4.0)
    audio_id = _audio_artifact(conn, tmp_path, audio_path)

    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            # Один и тот же дубль дважды: повтор клипа (припев) разрешён.
            "clips": [
                {"shot_id": str(shot), "attempt_id": str(attempt_id)},
                {"shot_id": str(shot), "attempt_id": str(attempt_id), "trim_end_s": 0.4},
            ],
            "audio_artifact_id": str(audio_id),
            "frame": "1280x720",
            "audio_start_s": 2.0,
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert (payload["width"], payload["height"]) == (1280, 720)
    assert payload["clip_count"] == 2
    assert 0.8 < payload["duration_s"] < 1.5

    store = BlobStore(tmp_path / "storage")
    export_path = store.resolve(store.key_for(payload["sha256"], ".mp4"))
    stream = _probe_video(export_path)
    assert (stream["width"], stream["height"]) == (1280, 720)

    metadata = conn.execute(
        text("SELECT metadata FROM artifacts WHERE id = :id"),
        {"id": uuid.UUID(payload["artifact_id"])},
    ).scalar_one()
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    assert metadata["frame"] == "1280x720"
    assert metadata["audio_start_s"] == 2.0


@needs_ffmpeg
def test_export_audio_start_requires_track(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    clip = _render_clip(tmp_path / "clip.mp4", color="red", duration_s=0.5, with_audio=False)
    attempt_id, _ = _video_attempt(conn, tmp_path, shot, source=clip)
    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [{"shot_id": str(shot), "attempt_id": str(attempt_id)}],
            "audio_start_s": 1.0,
        },
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["error"] == "invalid_audio_start"


def test_export_rejects_unknown_frame(api_client, project_id) -> None:
    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [{"shot_id": str(uuid.uuid4()), "attempt_id": str(uuid.uuid4())}],
            "frame": "640x480",
        },
    )
    assert response.status_code == 422


# --- G7: звуковые эффекты поверх итогового звука ---


def _render_silence(target: Path, *, duration_s: float) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration_s}",
            "-c:a", "aac", str(target),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return target


def _mean_volume_db(path: Path, start_s: float, duration_s: float) -> float:
    result = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{start_s}", "-t", f"{duration_s}",
            "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    for line in result.stderr.splitlines():
        if "mean_volume:" in line:
            return float(line.split("mean_volume:")[1].split("dB")[0])
    raise AssertionError(result.stderr[-500:])


def test_build_command_mixes_sfx_over_track(tmp_path) -> None:
    from app import assembly

    clip = assembly.ClipSource(
        path=tmp_path / "a.mp4", has_audio=False, trim_start_s=0.0, trim_end_s=4.0
    )
    effect = assembly.SfxSource(
        path=tmp_path / "rooster.wav", at_s=1.5, src_start_s=0.2, duration_s=1.0,
        gain_db=-6.0, fade_s=0.1,
    )
    command = assembly.build_command(
        [clip], tmp_path / "song.mp3", tmp_path / "out.mp4", sfx=[effect]
    )
    assert command.count("-i") == 3
    graph = command[command.index("-filter_complex") + 1]
    assert "[2:a]atrim=start=0.200:duration=1.000" in graph
    assert "volume=-6.00dB" in graph
    assert "afade=t=out:st=0.900:d=0.100" in graph
    assert "adelay=1500|1500[sfx0]" in graph
    assert "[amusic][sfx0]amix=inputs=2:duration=first" in graph
    assert command[command.index("[vcat]") + 2] == "[amix]"


@needs_ffmpeg
def test_export_mixes_sfx_from_audio_and_from_take(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    silent_shot = make_shot(scene_id=scene_id, sequence_no=1)
    rooster_shot = make_shot(scene_id=scene_id, sequence_no=2)
    silent = _render_clip(tmp_path / "silent.mp4", color="black", duration_s=2.0, with_audio=False)
    rooster = _render_clip(
        tmp_path / "rooster.mp4", color="orange", duration_s=1.0, with_audio=True
    )
    silent_attempt, _ = _video_attempt(conn, tmp_path, silent_shot, source=silent)
    rooster_attempt, _ = _video_attempt(conn, tmp_path, rooster_shot, source=rooster)
    music_id = _audio_artifact(conn, tmp_path, _render_silence(tmp_path / "m.m4a", duration_s=4.0))
    crow_id = _audio_artifact(conn, tmp_path, _render_audio(tmp_path / "crow.m4a", duration_s=1.0))

    response = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [
                {"shot_id": str(silent_shot), "attempt_id": str(silent_attempt)},
                {"shot_id": str(silent_shot), "attempt_id": str(silent_attempt)},
            ],
            "audio_artifact_id": str(music_id),
            "frame": "1280x720",
            "sfx": [
                {
                    "at_s": 1.0,
                    "audio_artifact_id": str(crow_id),
                    "duration_s": 0.5,
                    "label": "crow",
                },
                {
                    "at_s": 2.5,
                    "shot_id": str(rooster_shot),
                    "attempt_id": str(rooster_attempt),
                    "gain_db": -3,
                    "label": "rooster",
                },
            ],
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert 3.8 < payload["duration_s"] < 4.3

    store = BlobStore(tmp_path / "storage")
    export_path = store.resolve(store.key_for(payload["sha256"], ".mp4"))
    quiet = _mean_volume_db(export_path, 0.1, 0.6)
    crow = _mean_volume_db(export_path, 1.1, 0.3)
    gap = _mean_volume_db(export_path, 1.8, 0.4)
    rooster_level = _mean_volume_db(export_path, 2.7, 0.5)
    assert quiet < -60
    assert crow > -40
    assert gap < -60
    assert rooster_level > -45

    metadata = conn.execute(
        text("SELECT metadata FROM artifacts WHERE id = :id"),
        {"id": uuid.UUID(payload["artifact_id"])},
    ).scalar_one()
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    assert [item["label"] for item in metadata["sfx"]] == ["crow", "rooster"]
    assert metadata["sfx"][0]["duration_s"] == 0.5
    assert metadata["sfx"][1]["gain_db"] == -3.0


@needs_ffmpeg
def test_export_sfx_guards(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    mute = _render_clip(tmp_path / "mute.mp4", color="gray", duration_s=1.0, with_audio=False)
    attempt_id, _ = _video_attempt(conn, tmp_path, shot, source=mute)
    crow_id = _audio_artifact(conn, tmp_path, _render_audio(tmp_path / "crow.m4a", duration_s=1.0))
    clips = [{"shot_id": str(shot), "attempt_id": str(attempt_id)}]
    url = f"/api/projects/{project_id}/exports"

    both = api_client.post(
        url,
        json={
            "clips": clips,
            "sfx": [
                {
                    "at_s": 0.1,
                    "audio_artifact_id": str(crow_id),
                    "shot_id": str(shot),
                    "attempt_id": str(attempt_id),
                }
            ],
        },
    )
    assert both.status_code == 422

    late = api_client.post(
        url, json={"clips": clips, "sfx": [{"at_s": 5.0, "audio_artifact_id": str(crow_id)}]}
    )
    assert late.status_code == 422, late.text
    assert late.json()["detail"]["error"] == "sfx_out_of_range"

    no_audio = api_client.post(
        url,
        json={
            "clips": clips,
            "sfx": [{"at_s": 0.1, "shot_id": str(shot), "attempt_id": str(attempt_id)}],
        },
    )
    assert no_audio.status_code == 422, no_audio.text
    assert no_audio.json()["detail"]["error"] == "sfx_no_audio"
