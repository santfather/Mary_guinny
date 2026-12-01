"""WP-LTX-FAST-01: worker metrics are JSONL and never persist arbitrary fields."""

from __future__ import annotations

import json

from worker import render_metrics


def test_metrics_jsonl_excludes_unlisted_secret_fields(tmp_path, monkeypatch) -> None:
    path = tmp_path / "metrics.jsonl"
    monkeypatch.setenv("MARY_RENDER_METRICS", str(path))
    render_metrics.record(
        {
            "job_id": "job-1",
            "profile": "fast",
            "success": True,
            "total_s": 12.5,
            "token": "must-not-be-written",
            "prompt": "private user prompt",
        }
    )
    row = json.loads(path.read_text())
    assert row["job_id"] == "job-1"
    assert row["profile"] == "fast"
    assert row["peak_metal_mb"] is None
    assert "token" not in row
    assert "prompt" not in row
    assert "private" not in path.read_text()
