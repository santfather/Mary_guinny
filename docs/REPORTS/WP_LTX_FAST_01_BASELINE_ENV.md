# WP-LTX-FAST-01 — BASELINE ENVIRONMENT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-fast-01` from `057a627`.
> **No production DB/storage writes; no model deletion; no ComfyUI/model upgrade yet.**

## Hardware / OS

| Item | Value |
|---|---|
| Mac model | MacBook Pro `Mac15,6` |
| Chip | Apple M3 Pro |
| Unified memory | 19,327,352,832 bytes (18 GiB) |
| macOS | 27.2.1 (build 26B131) |
| Metal device | `Apple M3 Pro` / `applegpu_g15s` |
| Metal max recommended working set | 14,302,248,960 bytes (~13.3 GiB) |
| Disk before benchmarks | 154 GiB available (later 144 GiB after cache activity) |

## Runtime / versions (observed)

| Component | Installed | Latest observed | Status |
|---|---|---|---|
| ComfyUI | **0.42.0**, commit `0b05cd8a3683cbf0c291b1472bb8b64da41de9ae` | remote HEAD `3a5f239cb622d7d8b1706d0b63c469dfef2eaf73` | Not updated; compatibility review pending |
| ComfyUI custom node | `tanis2000/comfyui-ltx2-mlx` **0.2.1**, commit `d38b63abfffc32520cb31dd8b8471ba7bba52991` | same remote HEAD | Current |
| ComfyUI Python | 3.11.18 | — | Isolated runtime `.venv` |
| MLX | **0.32.4** | PyPI **0.32.5** | Not updated yet |
| mlx-metal | 0.32.4 | — | |
| mlx-lm | 0.32.2 | — | |
| ltx-pipelines-mlx | **0.18.0** | not on PyPI | Installed package |
| ltx-core-mlx | **0.18.0** | not on PyPI | Installed package |
| torch | 2.14.1 | — | Not used for LTX MLX path |
| transformers | 5.20.2 | — | |
| safetensors | 0.8.0 | — | |
| huggingface-hub | 2.3.0 | — | |
| comfyui-frontend-package | 1.57.1 | — | |
| comfyui-workflow-templates | 0.11.96 | — | |

Backend environment (not modified): Python 3.13, FastAPI/SQLAlchemy/Alembic;
ComfyUI runs in its own `.venv` with Python 3.11.

## Model / cache

- Model repo: `dgrauet/ltx-2.3-mlx-q4`.
- Cache: `~/.cache/huggingface/hub/models--dgrauet--ltx-2.3-mlx-q4`.
- Physical cache size (following symlinks): **167 GiB** across two cached revisions
  (`56a5866…` and `f306259…`); snapshot files are symlinks into shared blobs.
- Model config: LTX **2.3.0**, `AudioVideo`, 48 transformer layers, 32 heads,
  in/out channels 128.
- Quantization: **4-bit, group_size 64, transformer-block Linear weights only**.
- Components present: `transformer-dev`, `transformer-distilled`,
  `transformer-distilled-1.1`, VAE encoder/decoder, audio VAE, vocoder,
  spatial upscalers x1.5/x2, temporal upscaler x2, distilled LoRAs.
- Gemma encoder: `mlx-community/gemma-3-12b-it-4bit` (cached).
- No additional model was downloaded or deleted in this audit.

## Workflow

- Template: `comfyui-workflows/ltx23_mlx_q4_i2v.api.json`.
- SHA256: `62c7b6e103621a6b8f2bba7ccb7aa308c07f04286d793a2f6928fc58cc61bd4e`.
- Template currently: `distilled`, `low_ram=false`, 512×512, 73 frames, cfg 3.0,
  fps 24. Production adapter overrides resolution/frames per shot.
- Node loader: `LTX2MLXModelLoader` (model_dir, pipeline_type, low_ram).
- Node generate: `LTX2MLXGenerate` (prompt, image, width/height, num_frames,
  seed, cfg_scale, frame_rate, filename_prefix).
- The installed node schema does **not** expose `stage1_steps`, `stage2_steps`,
  `enable_teacache`, or compute dtype; those are upstream pipeline parameters,
  not current API inputs. This is recorded as a limitation, not silently assumed.

## Queue / GPU baseline

- Production jobs active: **0**; running attempts: **0**.
- ComfyUI port 8188 was stopped before the first test.
- No series run was started.
- Approved benchmark source: shot `2cd6feb3-f596-41f9-8470-2abb5e944ff0`
  (WP-02A continuation test), start artifact
  `3f0d2a9b-5e04-499f-9a8d-44afd405e17b`, image 576×1024,
  sha256 `e63b10eeecb6d1043dc0ecc926a182f4fc9509d57688351fa92ea4be6daf2fea`.
  Image copied read-only into `runtime/benchmarks/wp_ltx_fast_01/input/`; production
  storage was not modified.

## Memory baseline

Before the first GPU test:

- swap total 1024 MiB, used **567.5 MiB**;
- `memory_pressure` system-wide free **45%**;
- vm_stat compressor ~398k pages (16 KiB pages);
- no ComfyUI/worker process.

## Real GPU smoke (9 frames, 256×256)

Command: direct `ltx_pipelines_mlx.DistilledPipeline`, smoke profile.

| Metric | Result |
|---|---|
| Total | **637.1 s** |
| Peak process RSS | **4.99 GB** |
| Peak Metal | **3.83 GB** |
| Swap before / after | 567.5 MiB → 5.38 GiB |
| Swap delta | **+5.34 GB** |
| Output | h264 + aac, 256×256, 9 frames, 0.375 s |

The run completed, but the smoke result is **not a production benchmark**: the
9-frame/256px smoke was dominated by fixed 22B model compute and heavy swap.
At 30–60 s per denoise forward it is not a viable production setting.

## Blocked baseline

A 97-frame, 576×1024 distilled run was started. Before its first denoise step it
reached **84% memory pressure, 10.4 GB swap, ~3 GB available**. It was stopped
under the task's critical-pressure rule and is recorded as **BLOCKED — not a
completed benchmark**. The 193-frame production baseline was not attempted.

## Interpretation

- The q4 weights fit the 18 GiB machine only with tight headroom; macOS swap
  activity materially slows MLX forwards.
- The current node exposes only `low_ram` and pipeline type; `stage1_steps`,
  `stage2_steps`, TeaCache and compute dtype require a node/API extension.
- Real comparisons must use a lower-memory configuration and must not run while
  other memory-heavy apps are active.

## Status

| Item | Status |
|---|---|
| Environment audit | PASS |
| Real 9-frame GPU smoke | PASS (not production-representative) |
| 97f/576×1024 baseline | BLOCKED by memory pressure |
| 193f production baseline | NOT TESTED |
| Model/dependency update | NOT APPLIED yet |
| ComfyUI live smoke | NOT TESTED yet |

**Next:** implement profile/parameter plumbing and run a controlled memory-safe
matrix at 49/65/97 frames, then compare times and memory.
