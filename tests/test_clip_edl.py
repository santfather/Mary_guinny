"""WP-CLIP-EXPORT-01: расчёт склеек клипа в долю (scripts/clip_edl.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "clip_edl.py"
_SPEC = importlib.util.spec_from_file_location("clip_edl", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
edl = importlib.util.module_from_spec(_SPEC)
sys.modules["clip_edl"] = edl
_SPEC.loader.exec_module(edl)


def _cut(label: str, at_s: float, **extra) -> dict:
    return {
        "label": label,
        "shot_id": f"s{label}",
        "attempt_id": f"a{label}",
        "at_s": at_s,
        **extra,
    }


def test_snap_pulls_to_nearest_beat_within_tolerance() -> None:
    grid = [0.0, 0.5, 1.0, 1.5]
    assert edl.snap(0.62, grid, 0.25) == 0.5
    assert edl.snap(0.80, grid, 0.25) == 1.0
    assert edl.snap(0.80, grid, 0.1) == 0.80
    assert edl.snap(0.8, [], 0.25) == 0.8


def test_plan_clips_snaps_cuts_and_keeps_song_sync() -> None:
    cuts = edl.parse_cuts([_cut("01", 0.03), _cut("02", 2.1, clip_in_s=0.25), _cut("03", 3.9)])
    grid = [i * 0.5 for i in range(20)]
    planned = edl.plan_clips(cuts, 6.02, grid, fps=24, max_snap_s=0.25)

    assert [clip.song_start_s for clip in planned] == [0.0, 2.0, 4.0]
    assert planned[-1].song_end_s == 6.0
    # Сумма длительностей совпадает с отрезком песни — дрейфа нет.
    assert sum(clip.duration_s for clip in planned) == pytest.approx(6.0)
    assert planned[1].trim_start_s == pytest.approx(0.25)
    assert planned[1].trim_end_s == pytest.approx(2.25)
    for clip in planned:
        frames = clip.duration_s * 24
        assert frames == pytest.approx(round(frames))


def test_plan_clips_rejects_too_short_material() -> None:
    cuts = edl.parse_cuts([_cut("01", 0.0, clip_duration_s=2.0), _cut("02", 3.0)])
    with pytest.raises(edl.EdlError, match="дубль длится"):
        edl.plan_clips(cuts, 4.0, [], fps=24)


def test_plan_clips_rejects_cuts_collapsed_by_snapping() -> None:
    cuts = edl.parse_cuts([_cut("01", 0.0), _cut("02", 0.9), _cut("03", 1.1)])
    with pytest.raises(edl.EdlError, match="меньше кадра"):
        edl.plan_clips(cuts, 3.0, [0.0, 1.0, 2.0, 3.0], fps=24, max_snap_s=0.25)


def test_plan_clips_requires_ascending_cuts() -> None:
    cuts = edl.parse_cuts([_cut("01", 2.0), _cut("02", 1.0)])
    with pytest.raises(edl.EdlError, match="возрастанию"):
        edl.plan_clips(cuts, 3.0, [], fps=24)


def test_same_take_can_repeat_and_payload_starts_track_at_first_cut() -> None:
    cuts = edl.parse_cuts(
        [
            {"label": "a", "shot_id": "s", "attempt_id": "x", "at_s": 10.0},
            {"label": "b", "shot_id": "s", "attempt_id": "x", "at_s": 12.0, "clip_in_s": 1.0},
        ]
    )
    planned = edl.plan_clips(cuts, 13.5, [], fps=24)
    payload = edl.export_payload(planned, "audio-1", "1920x1080")
    assert payload["audio_start_s"] == 10.0
    assert payload["frame"] == "1920x1080"
    assert [clip["attempt_id"] for clip in payload["clips"]] == ["x", "x"]
    assert payload["clips"][1] == {
        "shot_id": "s",
        "attempt_id": "x",
        "trim_start_s": 1.0,
        "trim_end_s": 2.5,
    }


def test_grid_for_modes() -> None:
    timeline = {"beats": [0.5, 0.0, 1.0], "downbeats": [0.0, 2.0]}
    assert edl.grid_for(timeline, "beat") == [0.0, 0.5, 1.0]
    assert edl.grid_for(timeline, "downbeat") == [0.0, 2.0]
    assert edl.grid_for(timeline, "none") == []


def test_parse_cuts_reports_missing_field() -> None:
    with pytest.raises(edl.EdlError, match="склейка 1"):
        edl.parse_cuts([{"at_s": 0.0}])


def test_plan_sfx_converts_song_time_to_clip_time() -> None:
    cuts = edl.parse_cuts([_cut("01", 200.0), _cut("02", 210.0)])
    planned = edl.plan_clips(cuts, 220.0, [], fps=24)
    effects = edl.plan_sfx(
        [
            {
                "label": "rooster",
                "song_at_s": 213.4,
                "shot_id": "s",
                "attempt_id": "a",
                "gain_db": -4,
            }
        ],
        planned,
    )
    assert effects == [
        {"label": "rooster", "shot_id": "s", "attempt_id": "a", "gain_db": -4, "at_s": 13.4}
    ]
    payload = edl.export_payload(planned, "track", "1920x1080", effects)
    assert payload["sfx"][0]["at_s"] == 13.4


def test_plan_sfx_rejects_effect_outside_cut() -> None:
    cuts = edl.parse_cuts([_cut("01", 10.0)])
    planned = edl.plan_clips(cuts, 12.0, [], fps=24)
    with pytest.raises(edl.EdlError, match="вне собранного куска"):
        edl.plan_sfx([{"song_at_s": 30.0, "audio_artifact_id": "x"}], planned)
