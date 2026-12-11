#!/usr/bin/env bash
# ReShot Small depth for the WP-DIRECTION-AND-DEPTH-01 spike (separate venv).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT/runtime/spikes/reshot"
.venv/bin/reshot clip.mp4 -o depth.mp4 --control depth --model small \
  --quality fast --max-res 352 --metrics metrics.json
