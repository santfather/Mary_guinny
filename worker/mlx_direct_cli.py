"""Запуск `ltx_pipelines_mlx` CLI с теми же runtime-патчами Mary, что ставит нода ComfyUI.

Бэкенд `ltx23mlx` (worker/video_backends.py) рендерит без ComfyUI, но картинка и память
должны совпадать со штатным путём: нода при загрузке подключает
`pipeline/comfyui/mlx_decode_tiling.py` (VAE без «креста», MARY_VAE_TEMPORAL_TILE_FRAMES)
и `mlx_gemma_stream.py` (послойная Gemma, MARY_GEMMA_STREAM). Кэш эмбеддингов промпта
в одноразовом процессе бесполезен и не ставится.

Запуск: `<python venv ComfyUI> worker/mlx_direct_cli.py generate --distilled ...`
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def install_patches() -> None:
    sys.path.insert(0, str(REPO_ROOT))
    for name in ("mlx_decode_tiling", "mlx_gemma_stream"):
        try:
            module = __import__(f"pipeline.comfyui.{name}", fromlist=["install"])
            print(f"[mary {name}] {module.install()}", file=sys.stderr, flush=True)
        except Exception as error:  # noqa: BLE001 — как в ноде: без патча рендер всё равно идёт
            print(f"[mary {name}] патч не установлен: {error}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["ic-lora"]:
        # Вплавленная в q4-веса LoRA теряет силу при повторном квантовании; отдельно — нет.
        os.environ.setdefault("LTX2_LORA_MODE", "unfused")
    install_patches()
    from ltx_pipelines_mlx.cli import main

    sys.argv[0] = "ltx-2-mlx"
    main()
