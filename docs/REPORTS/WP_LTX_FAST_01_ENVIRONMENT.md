# WP-LTX-FAST-01 — ENVIRONMENT / UPDATE RECORD

## Baseline (before changes)

| Component | Baseline |
|---|---|
| ComfyUI | 0.42.0, commit `0b05cd8a3683cbf0c291b1472bb8b64da41de9ae` |
| ComfyUI frontend | 1.57.1 |
| workflow templates | 0.11.96 |
| embedded docs | 0.5.14 |
| comfy-kitchen | 0.2.40 |
| MLX / mlx-metal | 0.32.4 / 0.32.4 |
| mlx-lm | 0.32.2 |
| ltx-pipelines-mlx | 0.18.0 |
| ltx-core-mlx | 0.18.0 |
| custom node | `tanis2000/comfyui-ltx2-mlx` 0.2.1, `d38b63ab…` |
| Python runtime | 3.11.18 |
| Hardware | M3 Pro, 18 GiB unified, Metal working set ~13.3 GiB |
| Model | `dgrauet/ltx-2.3-mlx-q4`, int4 g64 transformer-only, model 2.3.0 |

## Applied updates

| Component | New | Reason / result |
|---|---|---|
| ComfyUI | **0.47.0**, commit `4ff9e8438fef74e5953a852e9ce22b738f0c837a` | stable tag; startup + object_info + real render PASS |
| comfyui-frontend-package | **1.59.15** | matches ComfyUI 0.47 requirement |
| comfyui-workflow-templates | **0.11.123** | matches ComfyUI 0.47 requirement |
| comfyui-embedded-docs | **0.5.18** | matches ComfyUI 0.47 requirement |
| comfy-kitchen | **0.2.42** | matches ComfyUI 0.47 requirement |
| MLX / mlx-metal | **0.32.5 / 0.32.5** | latest PyPI patch; import + Metal + LTX pipelines + real render PASS |
| Custom LTX node | 0.2.1, unchanged upstream | remote HEAD equals installed `d38b63ab…` |
| ltx-pipelines-mlx / ltx-core-mlx | 0.18.0 / 0.18.0 | no newer PyPI release; no safe alternative to update |
| Models | no new download / no deletion | q4 + Gemma + VAE/upscalers already cached; 167 GiB cache |

Rollback:
- ComfyUI backup branch `backup/comfyui-0.42.0-0b05cd8` at the old commit.
- Custom node backup: `runtime/ComfyUI/custom_nodes/comfyui-ltx2-mlx/nodes/generate.py.bak-wp-ltx-fast-01` (old SHA `93029047…`).
- pip freeze before/after saved in `/tmp/ltx-fast-comfyui-freeze-{before,after}.txt`.

## Runtime patch (not upstream update)

`tanis2000/comfyui-ltx2-mlx` `LTX2MLXGenerate` gained optional:
`stage1_steps`, `stage2_steps`, `enable_teacache`; patched node SHA
`f7c95711c05211cc4828cface7ac7cc92a5f8dcfa0bc657084fa04a708877d68`.
The tracked workflow template now carries these fields. Deployment requires the
runtime patch; without it, new jobs must not be rolled out.

## Compatibility evidence

- `GET /system_stats`: ComfyUI **0.47.0**, required frontend/templates match installed.
- Workflow template hash changed `62c7b6e1…` → `e38c9101…` (new stage/TeaCache
  fields); old workflow hash is preserved in Git history.
- `GET /object_info/LTX2MLXGenerate`: all 13 required inputs present, including new
  `stage1_steps=8`, `stage2_steps=3`, `enable_teacache=false`.
- ComfyUI API smoke: `/upload/image` → `/prompt` → `/history` success;
  `LTX2MLXGenerate` executed through the existing custom node.
- Updated ComfyUI/MLX 49f/8+2/576×1024 smoke: **195.4 s** wall time,
  VAE decode 22.1 s, prompt success, output 49 frames / 24 fps / h264.

## Unchanged

- Production database/storage and queue.
- Model files and weights.
- Backend Python environment (no dependency change).
- No production migration or series run.
