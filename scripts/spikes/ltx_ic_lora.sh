#!/usr/bin/env bash
# IC-LoRA depth spike: official Lightricks LTX-2.3 Union Control, separate process.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
PROMPT="$(tr '\n' ' ' < runtime/spikes/reshot/prompt.txt)"
LTX2_LORA_MODE=unfused runtime/ComfyUI/.venv/bin/python scripts/spikes/ltx_peak_wrapper.py \
  ic-lora --prompt "$PROMPT" \
  --lora Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control 1.0 \
  --video-conditioning runtime/spikes/reshot/depth49.mp4 1.0 \
  --image runtime/spikes/reshot/keyframe.png 0 1.0 \
  --height 640 --width 352 --frames 49 --frame-rate 24 --low-ram \
  --seed 42 --model dgrauet/ltx-2.3-mlx-q4 \
  --output runtime/spikes/reshot/ic_lora.mp4
