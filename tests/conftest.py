"""Общие фикстуры тестов воркера."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "worker"))


@pytest.fixture(autouse=True)
def _no_real_ltx25(monkeypatch):
    """Тесты не видят настоящих весов LTX-2.5 на машине: путь по умолчанию — ComfyUI.

    Иначе тест, рассчитанный на фейковый ComfyUI, запустил бы реальный рендер через CLI.
    """

    import video_backends

    monkeypatch.delenv("MARY_VIDEO_BACKEND", raising=False)
    monkeypatch.delenv("MARY_A2V_BACKEND", raising=False)
    monkeypatch.setattr(video_backends, "ltx25_available", lambda: False)
