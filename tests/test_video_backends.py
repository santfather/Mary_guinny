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


def test_ltx25_uses_direct_mlx_with_open_pack(monkeypatch, tmp_path):
    monkeypatch.delenv("MARY_MLX_MODE", raising=False)
    backend = video_backends.selected_backend("ltx25")
    cmd = backend.build_command(
        image=tmp_path / "s.png", prompt="p", width=576, height=1024,
        frames=97, fps=24, seed=42, output=tmp_path / "o.mp4",
    )
    assert cmd[1].endswith("mlx_direct_cli.py") and cmd[2:4] == ["generate", "--distilled"]
    assert cmd[cmd.index("--model") + 1].endswith("ltx25-q8")
    assert "--low-ram" in cmd and cmd[cmd.index("-f") + 1] == "97"


def test_end_anchor_goes_after_start_frame(monkeypatch, tmp_path):
    monkeypatch.delenv("MARY_MLX_MODE", raising=False)
    monkeypatch.delenv("MARY_MLX_CRF", raising=False)
    anchor = video_backends.Anchor(tmp_path / "end.png", 72, 0.9)
    for backend in (
        video_backends.selected_backend("ltx23mlx"),
        video_backends.control_backend(tmp_path / "depth.mp4", 1.0),
    ):
        cmd = backend.build_command(
            image=tmp_path / "s.png", prompt="p", width=448, height=832,
            frames=73, fps=24, seed=42, output=tmp_path / "o.mp4", anchors=(anchor,),
        )
        images = [i for i, part in enumerate(cmd) if part == "--image"]
        assert len(images) == 2
        assert cmd[images[0] + 1:images[0] + 4] == [str(tmp_path / "s.png"), "0", "1.0"]
        assert cmd[images[1] + 1:images[1] + 4] == [str(tmp_path / "end.png"), "72", "0.9"]


def test_anchored_backend_defaults_to_direct_mlx(monkeypatch):
    monkeypatch.delenv("MARY_VIDEO_BACKEND", raising=False)
    assert video_backends.anchored_backend().name == "ltx23mlx"
    monkeypatch.setenv("MARY_VIDEO_BACKEND", "ltx25")
    assert video_backends.anchored_backend().name == "ltx25"
    monkeypatch.setenv("MARY_VIDEO_BACKEND", "k6lite")
    with pytest.raises(ValueError):
        video_backends.anchored_backend()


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


def test_ltx23mlx_defaults_match_bf16_profile(monkeypatch, tmp_path):
    for name in ("MARY_MLX_MODE", "MARY_MLX_CRF", "MARY_MLX_ENHANCE_PROMPT", "MARY_MLX_NEGATIVE",
                 "MARY_MLX_EXTRA_ARGS", "MARY_MLX_STAGE1_STEPS", "MARY_MLX_STAGE2_STEPS"):
        monkeypatch.delenv(name, raising=False)
    backend = video_backends.selected_backend("ltx23mlx")
    command = backend.build_command(
        image=tmp_path / "start.png", prompt="p", width=832, height=448,
        frames=97, fps=24, seed=7, output=tmp_path / "o.mp4",
    )
    assert command[1].endswith("mlx_direct_cli.py") and command[2:4] == ["generate", "--distilled"]
    assert command[command.index("--model") + 1] == "dgrauet/ltx-2.3-mlx-q4"
    assert command[command.index("--image") + 1:command.index("--image") + 4] == [str(tmp_path / "start.png"), "0", "1.0"]
    assert "--low-ram" in command and "--enhance-prompt" not in command and "--nag" not in command


def test_ltx23mlx_options(monkeypatch, tmp_path):
    monkeypatch.setenv("MARY_MLX_MODE", "one-stage")
    monkeypatch.setenv("MARY_MLX_CRF", "18")
    monkeypatch.setenv("MARY_MLX_ENHANCE_PROMPT", "1")
    monkeypatch.setenv("MARY_MLX_NEGATIVE", "blurry, deformed face")
    monkeypatch.setenv("MARY_MLX_EXTRA_ARGS", "--stg-scale 1.0")
    backend = video_backends.selected_backend("ltx23mlx")
    command = backend.build_command(
        image=tmp_path / "s.png", prompt="p", width=832, height=448,
        frames=97, fps=24, seed=7, output=tmp_path / "o.mp4",
    )
    assert "--one-stage" in command
    i = command.index("--image")
    assert command[i + 1:i + 6] == [str(tmp_path / "s.png"), "0", "1.0", "auto", "18"]
    assert "--enhance-prompt" in command
    assert command[command.index("--negative-prompt") + 1] == "blurry, deformed face"
    assert "--nag" not in command  # NAG только для distilled; у dev-режимов есть CFG
    assert command[-2:] == ["--stg-scale", "1.0"]


def test_ltx23mlx_rejects_unknown_mode(monkeypatch, tmp_path):
    import pytest

    monkeypatch.setenv("MARY_MLX_MODE", "turbo")
    with pytest.raises(ValueError):
        video_backends.selected_backend("ltx23mlx").build_command(
            image=tmp_path / "s.png", prompt="p", width=8, height=8, frames=9, fps=24, seed=1, output=tmp_path / "o.mp4",
        )


def test_control_backend_follows_depth_in_one_stage(tmp_path):
    backend = video_backends.control_backend(tmp_path / "depth.mp4", 0.8)
    command = backend.build_command(
        image=tmp_path / "start.png", prompt="p", width=832, height=448,
        frames=97, fps=24, seed=7, output=tmp_path / "o.mp4",
    )
    assert command[2] == "ic-lora"
    at = command.index("--video-conditioning")
    assert command[at + 1:at + 3] == [str(tmp_path / "depth.mp4"), "0.8"]
    assert command[command.index("--lora") + 1] == video_backends.UNION_CONTROL_LORA
    # Во второй стадии контроль не действует, поэтому рендер одностадийный.
    assert "--single-stage" in command and "--low-ram" in command


def test_default_is_ltx25_when_weights_present(monkeypatch, tmp_path):
    """2026-12-25: LTX-2.5 по умолчанию, если его веса на месте; иначе ComfyUI 2.3."""

    assert video_backends.selected_backend() is None
    monkeypatch.setattr(video_backends, "ltx25_available", lambda: True)
    assert video_backends.selected_backend().name == "ltx25"
    assert video_backends.anchored_backend().name == "ltx25"
    control = video_backends.control_backend(tmp_path / "depth.mp4", 1.0)
    assert control.name == "ltx25control" and control.model.endswith("ltx25-q8")
    monkeypatch.setenv("MARY_VIDEO_BACKEND", "ltx23")
    assert video_backends.selected_backend() is None
    assert video_backends.control_backend(tmp_path / "depth.mp4", 1.0).name == "ltx23control"


def test_ltx25_available_checks_transformer(monkeypatch, tmp_path):
    monkeypatch.setenv("MARY_LTX25_MODEL", str(tmp_path))
    check = video_backends.__dict__["_ltx25_files_present"]
    assert check() is False
    (tmp_path / "transformer-distilled.safetensors").write_bytes(b"")
    assert check() is True
