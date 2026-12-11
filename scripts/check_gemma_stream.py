#!/usr/bin/env python3
"""Точность послойного Gemma 3: 49 hidden + итоговые эмбеддинги, пик памяти.

Запуск в ComfyUI venv:
  runtime/ComfyUI/.venv/bin/python scripts/check_gemma_stream.py \
      --model-dir dgrauet/ltx-2.3-mlx-q4 --prompt "..." --prompt "..." --prompt "..."

Обычный путь загружает Gemma+коннектор целиком; послойный — MARY_GEMMA_STREAM.
Сравнение np.array_equal. Это измерительный скрипт, не тест.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.comfyui import mlx_gemma_stream as stream  # noqa: E402


def _np(value):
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
    from ltx_pipelines_mlx.utils.blocks import PromptEncoder

    probe = PromptEncoder(args.model_dir)
    connector = Path(str(probe.model_dir)) / "connector.safetensors"
    try:
        connector_mb = connector.stat().st_size / 1048576
    except OSError:
        connector_mb = float("nan")
    print(f"MARY_GEMMA_CONNECTOR_MB {connector_mb:.0f}", flush=True)

    original_load = PromptEncoder.load
    failed = False
    normals = []
    for prompt in args.prompt:
        pe = PromptEncoder(args.model_dir)
        mx.reset_peak_memory()
        original_load(pe)
        max_length = int(os.environ.get("LTX2_GEMMA_MAX_LENGTH", "1024"))
        hidden, mask = pe._text_encoder.encode_all_layers(prompt, max_length=max_length)
        normal_video, normal_audio = pe._feature_extractor(hidden, attention_mask=mask)
        mx.eval(hidden, normal_video, normal_audio)
        normals.append(
            (
                [_np(item) for item in hidden],
                _np(normal_video),
                _np(normal_audio),
                mx.get_peak_memory(),
            )
        )
        pe.free()
        aggressive_cleanup()

    status = stream.install(env={**os.environ, stream.ENV: "1"}, version=stream.EXPECTED_VERSION)
    if status not in ("patched", "already-patched"):
        print(f"FAIL: stream install {status!r}", file=sys.stderr)
        return 2

    for index, prompt in enumerate(args.prompt, 1):
        pe_stream = PromptEncoder(args.model_dir)
        mx.reset_peak_memory()
        hidden2, mask2, video2, audio2 = stream.stream_encode(
            pe_stream, prompt, max_length=int(os.environ.get("LTX2_GEMMA_MAX_LENGTH", "1024"))
        )
        stream_peak = mx.get_peak_memory()
        hidden2_np = [_np(item) for item in hidden2]
        video2_np, audio2_np = _np(video2), _np(audio2)
        pe_stream.free()
        aggressive_cleanup()

        normal_hidden, normal_v, normal_a, normal_peak = normals[index - 1]
        import numpy as np

        hidden_ok = len(hidden2_np) == len(normal_hidden) and all(
            np.array_equal(a, b) for a, b in zip(normal_hidden, hidden2_np)
        )
        final_ok = np.array_equal(normal_v, video2_np) and np.array_equal(normal_a, audio2_np)
        print(
            f"MARY_GEMMA_STREAM prompt={index} hidden={len(hidden2_np)} "
            f"hidden_equal={hidden_ok} final_equal={final_ok} "
            f"normal_peak_mb={normal_peak/1048576:.0f} stream_peak_mb={stream_peak/1048576:.0f}",
            flush=True,
        )
        failed = failed or not hidden_ok or not final_ok
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
