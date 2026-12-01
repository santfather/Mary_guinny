"""Structured per-job render metrics (WP-LTX-FAST-01).

The worker cannot read ComfyUI's Metal counters from another process, so those
fields are explicitly null rather than fabricated. The benchmark harness records
the authoritative GPU memory measurements.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

DEFAULT_METRICS_PATH = Path("runtime/logs/render_metrics.jsonl")


def _swap_mb() -> int | None:
    try:
        out = subprocess.run(
            ["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, check=False
        ).stdout
        for part in out.replace("=", " ").split():
            if part.endswith("M"):
                return int(float(part[:-1]))
    except (OSError, ValueError):
        return None
    return None


def _rss_mb() -> int | None:
    try:
        import psutil

        return int(psutil.Process().memory_info().rss / (1024 * 1024))
    except Exception:
        return None


def metrics_path() -> Path:
    raw = os.environ.get("MARY_RENDER_METRICS")
    return Path(raw) if raw else DEFAULT_METRICS_PATH


def record(record: dict[str, Any]) -> None:
    path = metrics_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "scope": "worker_process",
        "peak_rss_mb": _rss_mb(),
        "swap_mb": _swap_mb(),
        "peak_metal_mb": None,
        "metal_note": "ComfyUI runs in a separate process; not measured by worker",
        **record,
    }
    # Never write caller-supplied secrets: only the explicitly listed fields.
    allowed = {
        "ts", "scope", "job_id", "attempt_id", "profile", "model", "model_hash",
        "workflow_version", "seed", "width", "height", "frames", "fps", "steps",
        "stage1_steps", "stage2_steps", "quantization", "compute_dtype", "low_ram",
        "teacache", "total_s", "load_s", "prompt_s", "denoise_s", "vae_s",
        "peak_rss_mb", "swap_mb", "swap_before_mb", "swap_after_mb", "peak_metal_mb",
        "metal_note", "output_bytes", "success", "error_code",
    }
    with path.open("a") as f:
        f.write(json.dumps({k: v for k, v in payload.items() if k in allowed}, ensure_ascii=False) + "\n")
