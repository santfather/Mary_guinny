#!/usr/bin/env python3
"""Проверка точности кэша промпта на реальной Gemma 3 (ComfyUI venv).

Запуск:
  runtime/ComfyUI/.venv/bin/python scripts/check_prompt_cache.py \
      --model-dir dgrauet/ltx-2.3-mlx-q4 --prompt "..." --prompt "..." --prompt "..."

Сравнивает эмбеддинги обычного пути (оригинальные методы) и кэша
(промах + попадание в память) через np.array_equal. Модели загружаются
только здесь, по одному разу на промпт; это измерительный скрипт, не тест.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.comfyui import mlx_prompt_cache as cache  # noqa: E402


def _array(value):
    import mlx.core as mx
    import numpy as np

    return np.array(value.astype(mx.float32))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", default="dgrauet/ltx-2.3-mlx-q4")
    parser.add_argument("--prompt", action="append", required=True)
    parser.add_argument("--max-length", type=int, default=None)
    args = parser.parse_args()
    if args.max_length:
        os.environ["LTX2_GEMMA_MAX_LENGTH"] = str(args.max_length)

    import mlx.core as mx
    from ltx_core_mlx.utils.memory import aggressive_cleanup
    from ltx_pipelines_mlx.distilled import DistilledPipeline

    cache.CACHE.clear()
    status = cache.install(
        DistilledPipeline,
        env={**os.environ, cache.ENV: "1"},
        version=cache.EXPECTED_VERSION,
        cache=cache.CACHE,
    )
    if status != "patched" and status != "already-patched":
        print(f"FAIL: install status {status!r}", file=sys.stderr)
        return 2
    original_load = DistilledPipeline._MARY_PROMPT_CACHE_ORIGINAL_LOAD
    original_encode = DistilledPipeline._MARY_PROMPT_CACHE_ORIGINAL_ENCODE
    pipeline = DistilledPipeline(args.model_dir, low_memory=True)
    failed = False
    try:
        for index, prompt in enumerate(args.prompt, 1):
            mx.reset_peak_memory()
            original_load(pipeline)
            normal_v, normal_a = original_encode(pipeline, prompt)
            normal_peak = mx.get_peak_memory()
            pipeline.prompt_encoder.free()
            aggressive_cleanup()

            mx.reset_peak_memory()
            cache.CACHE.clear()
            miss_v, miss_a = pipeline._encode_text(prompt)
            miss_peak = mx.get_peak_memory()
            mx.reset_peak_memory()
            hit_v, hit_a = pipeline._encode_text(prompt)
            hit_peak = mx.get_peak_memory()
            print(
                f"MARY_ENCODE_PEAK prompt={index} normal_mb={normal_peak/1048576:.0f} "
                f"miss_mb={miss_peak/1048576:.0f} hit_mb={hit_peak/1048576:.0f}",
                flush=True,
            )
            pipeline.prompt_encoder.free()
            aggressive_cleanup()

            checks = {
                "miss": (_array(miss_v), _array(miss_a)),
                "hit": (_array(hit_v), _array(hit_a)),
            }
            expected = (_array(normal_v), _array(normal_a))
            import numpy as np

            for name, (video, audio) in checks.items():
                ok = np.array_equal(video, expected[0]) and np.array_equal(audio, expected[1])
                print(f"prompt {index} {name}: {'OK' if ok else 'MISMATCH'}")
                failed = failed or not ok
    finally:
        pipeline.prompt_encoder.free()
        aggressive_cleanup()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
