"""Выбор тайлинга декодера VAE без пространственного «креста» (pipeline/comfyui/mlx_decode_tiling.py)."""

from __future__ import annotations

import types
from dataclasses import dataclass

import pytest

from pipeline.comfyui import mlx_decode_tiling as patch


@dataclass
class _Temporal:
    tile_size_in_frames: int
    tile_overlap_in_frames: int = 0


@dataclass
class _Tiling:
    spatial_config: object | None = None
    temporal_config: _Temporal | None = None


def _fake_vae(default: _Tiling | None, peak_gib: float, budget_gib: float = 9.0) -> types.ModuleType:
    vae = types.ModuleType("fake_vae")
    vae.TilingConfig = _Tiling
    vae.TemporalTilingConfig = _Temporal
    vae._compute_decode_tiling = lambda shape, frame_rate=24.0, budget_bytes=None: default
    vae._temporal_tile = lambda frames, rate: _Temporal(frames, 0)
    vae.decode_budget_bytes = lambda: int(budget_gib * 2**30)
    vae.estimate_decode_peak_bytes = lambda shape, tiling: int(peak_gib * 2**30)
    vae.describe_decode_tiling = lambda tiling: "t"
    return vae


def test_env_parsing() -> None:
    assert patch.temporal_frames_from_env(None) is None
    assert patch.temporal_frames_from_env("0") is None
    assert patch.temporal_frames_from_env("16") == 16
    for bad in ("12", "8", "x"):
        with pytest.raises(ValueError):
            patch.temporal_frames_from_env(bad)


def test_install_is_off_without_env() -> None:
    vae = _fake_vae(_Tiling(spatial_config=object()), peak_gib=4.9)
    original = vae._compute_decode_tiling
    assert patch.install(vae, env={}) is False
    assert vae._compute_decode_tiling is original


def test_spatial_tiling_replaced_by_temporal_when_it_fits() -> None:
    vae = _fake_vae(_Tiling(spatial_config=object(), temporal_config=_Temporal(40, 8)), peak_gib=4.9)
    assert patch.install(vae, env={patch.ENV: "16"}) is True
    tiling = vae._compute_decode_tiling((1, 128, 13, 27, 15), frame_rate=24.0)
    assert tiling.spatial_config is None
    assert tiling.temporal_config == _Temporal(16, 8)  # перекрытие не меньше 8 кадров


def test_keeps_library_choice_when_over_budget_or_not_spatial() -> None:
    spatial = _Tiling(spatial_config=object())
    vae = _fake_vae(spatial, peak_gib=12.0)
    patch.install(vae, env={patch.ENV: "16"})
    assert vae._compute_decode_tiling((1, 128, 13, 32, 18)) is spatial

    temporal_only = _Tiling(temporal_config=_Temporal(80, 24))
    vae = _fake_vae(temporal_only, peak_gib=1.0)
    patch.install(vae, env={patch.ENV: "16"})
    assert vae._compute_decode_tiling((1, 128, 13, 16, 9)) is temporal_only
