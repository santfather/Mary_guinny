"""Run the LTX CLI and print MLX peak memory after it returns (spike only)."""
from __future__ import annotations
import sys
import mlx.core as mx
from ltx_pipelines_mlx.cli import main

sys.argv = ["ltx-2-mlx", *sys.argv[1:]]
try:
    main()
finally:
    print(f"MARY_PEAK_METAL_MB {mx.get_peak_memory() / 1048576:.0f}", flush=True)
