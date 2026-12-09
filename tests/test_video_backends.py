"""Бенчмарк-бэкенды воркера: выбор по MARY_VIDEO_BACKEND и сборка CLI."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "worker"))

import video_backends  # noqa: E402


def test_default_is_comfy_ltx23(monkeypatch):
    monkeypatch.delenv("MARY_VIDEO_BACKEND", raising=False)
    assert video_backends.selected_backend() is None
    assert video_backends.selected_backend("ltx23") is None


def test_unknown_backend_rejected():
    with pytest.raises(ValueError):
        video_backends.selected_backend("nope")


def test_ltx25_command(tmp_path):
    backend = video_backends.selected_backend("ltx25")
    cmd = backend.build_command(
        image=tmp_path / "s.png", prompt="p", width=576, height=1024,
        frames=97, fps=24, seed=42, output=tmp_path / "o.mp4",
    )
    assert cmd[1:5] == ["-m", "ltx_pipelines_mlx", "generate", "--distilled"]
    assert "--low-ram" in cmd and cmd[cmd.index("-f") + 1] == "97"


def test_k6_size_and_audio_caption(tmp_path):
    backend = video_backends.selected_backend("k6lite")
    assert backend.render_size(576, 1024) == (480, 864)
    cmd = backend.build_command(
        image=tmp_path / "s.png", prompt='He asks: "Девушка, привет?" Calm.', width=480, height=864,
        frames=97, fps=24, seed=42, output=tmp_path / "o.mp4",
    )
    prompt = cmd[cmd.index("--prompt") + 1]
    assert '<AUDCAP>A man speaks clearly in Russian: "Девушка, привет?"' in prompt
    assert prompt.endswith("<ENDAUDCAP>")
