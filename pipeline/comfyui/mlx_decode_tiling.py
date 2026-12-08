"""Декодирование VAE LTX-2.3 MLX без пространственных швов («крест» по центру кадра).

`ltx_core_mlx` при нехватке бюджета памяти режет кадр 576×1024 / 480×864 на 2×2 тайла по
512 px с перекрытием 32 px; на стыках по центру остаётся блеклая полоса. Короткие временные
тайлы (весь кадр целиком, 16 кадров) он пробует только после пространственной лестницы, хотя
при 480×864 они укладываются в тот же объём (~4,9 ГБ).

`install()` подменяет выбор тайлинга: если переменная `MARY_VAE_TEMPORAL_TILE_FRAMES=N`
задана, а авто-выбор режет кадр пространственно, берётся «только время, N кадров», при
условии что оценка пика не выше бюджета. Иначе — поведение библиотеки без изменений.
Вызывается из узла ComfyUI `comfyui-ltx2-mlx` при загрузке.
"""

from __future__ import annotations

import os
import sys
from types import ModuleType
from typing import Any

ENV = "MARY_VAE_TEMPORAL_TILE_FRAMES"


def temporal_frames_from_env(raw: str | None) -> int | None:
    """`16` → 16; пусто/0 — выключено. Кратно 8, не меньше 16."""

    if raw is None or not raw.strip() or raw.strip() == "0":
        return None
    frames = int(raw)
    if frames < 16 or frames % 8 != 0:
        raise ValueError(f"{ENV}: ожидается кратное 8 и ≥16, получено {raw!r}")
    return frames


def choose_tiling(vae: Any, latent_shape: tuple[int, ...], frame_rate: float, frames: int,
                  budget_bytes: int | None = None) -> Any:
    """Тайлинг для `latent_shape`: временной вместо пространственного, если влезает в бюджет."""

    default = vae._ORIGINAL_COMPUTE_DECODE_TILING(latent_shape, frame_rate=frame_rate, budget_bytes=budget_bytes)
    if default is None or default.spatial_config is None:
        return default
    budget = budget_bytes if budget_bytes is not None else vae.decode_budget_bytes()
    # У библиотеки для коротких тайлов перекрытие 0 — жёсткие стыки по времени; берём ≥8 кадров.
    base = vae._temporal_tile(frames, frame_rate)
    overlap = max(8, base.tile_overlap_in_frames)
    candidate = vae.TilingConfig(
        temporal_config=vae.TemporalTilingConfig(tile_size_in_frames=frames, tile_overlap_in_frames=overlap)
    )
    if vae.estimate_decode_peak_bytes(tuple(latent_shape), candidate) <= budget:
        return candidate
    return default


def install(vae: ModuleType | None = None, env: dict[str, str] | None = None) -> bool:
    """Подменяет `_compute_decode_tiling` в модуле VAE. True — подмена активна."""

    frames = temporal_frames_from_env((env if env is not None else os.environ).get(ENV))
    if frames is None:
        return False
    if vae is None:
        from ltx_core_mlx.model.video_vae import video_vae as vae  # type: ignore[no-redef]
    if not hasattr(vae, "_ORIGINAL_COMPUTE_DECODE_TILING"):
        vae._ORIGINAL_COMPUTE_DECODE_TILING = vae._compute_decode_tiling

    def _compute(latent_shape: tuple[int, ...], frame_rate: float = 24.0, budget_bytes: int | None = None) -> Any:
        tiling = choose_tiling(vae, latent_shape, frame_rate, frames, budget_bytes)
        print(f"[mary vae-decode] {vae.describe_decode_tiling(tiling) if tiling else 'untiled'}",
              file=sys.stderr, flush=True)
        return tiling

    vae._compute_decode_tiling = _compute
    # blocks.py импортирует функцию по имени — подменяем и там.
    blocks = sys.modules.get("ltx_pipelines_mlx.utils.blocks")
    if blocks is not None and hasattr(blocks, "_compute_decode_tiling"):
        blocks._compute_decode_tiling = _compute
    return True
