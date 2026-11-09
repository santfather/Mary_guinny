"""Версия backend для проверки «живой процесс = текущий код» (T-08).

Никаких секретов и путей: только версия API, git SHA (или unknown), dirty-флаг
и время старта процесса. Значения кэшируются на старте приложения.
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from app.config import REPO_ROOT

API_VERSION = "0.1.0"


def _git(args: list[str]) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(REPO_ROOT), *args],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def build_info() -> dict[str, object]:
    build_sha = (os.environ.get("MARY_BUILD_SHA") or "").strip() or _git(
        ["rev-parse", "HEAD"]
    )
    dirty_env = os.environ.get("MARY_BUILD_DIRTY")
    if dirty_env is not None:
        dirty = dirty_env.strip().lower() in ("1", "true", "yes", "dirty")
    else:
        status = _git(["status", "--porcelain"])
        dirty = bool(status) if status is not None else None
    return {
        "api": "mary-studio",
        "version": API_VERSION,
        "build_sha": build_sha or "unknown",
        "dirty": dirty,
    }


def started_at() -> str:
    return datetime.now(timezone.utc).isoformat()
