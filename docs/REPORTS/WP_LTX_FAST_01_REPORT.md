# WP-LTX-FAST-01 — LTX-2.3 MLX OPTIMIZATION REPORT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-fast-01` (from `057a627`).
> **Hardware:** MacBook Pro M3 Pro, 18 GiB unified memory, macOS 27.2.1.
> **Scope:** real GPU measurements, code/runtime profiles, dependency update; no production DB migration, no series queue, no model deletion.

## 1. Executive summary

- Real MLX/ComfyUI inference was run on the approved shot
  `2cd6feb3-f596-41f9-8470-2abb5e944ff0` (start keyframe 576×1024).
- The original **97f `low_ram=false` configuration was BLOCKED** by memory
  pressure: 84% used, 10.4 GB swap, ~3 GB available before its first denoise.
  It is not a completed baseline.
- A memory-safe 97f configuration (`distilled 8+3`, `low_ram=true`) completed in
  **411.8 s** on the updated runtime.
- `distilled 8+2`, `low_ram=true` completed 97f in **330.2 s** (**1.25×** vs safe),
  but contact sheets show last-frame facial distortion. It is **not approved**.
- Updated ComfyUI/MLX also reduced the old safe 97f time from **563.0 s → 411.8 s**
  (**1.37×**), without changing the 8+3 quality procedure.
- Recommended candidate: **SAFE (distilled 8+3, low_ram=true)** on ComfyUI 0.47.0 /
  MLX 0.32.5. No production default was switched.

## 2. Updated components

| Component | Old | New | Evidence |
|---|---|---|---|
| ComfyUI | 0.42.0 `0b05cd8` | **0.47.0 `4ff9e843`** | stable tag; startup + API render PASS |
| frontend | 1.57.1 | **1.59.15** | matches ComfyUI 0.47 |
| workflow templates | 0.11.96 | **0.11.123** | matches |
| embedded docs | 0.5.14 | **0.5.18** | matches |
| comfy-kitchen | 0.2.40 | **0.2.42** | matches |
| MLX / mlx-metal | 0.32.4 | **0.32.5** | import, Metal device, LTX pipeline, real render |
| custom LTX node | 0.2.1 `d38b63a` | unchanged (remote HEAD same) | object_info + render |
| ltx-pipelines/mlx | 0.18.0 | 0.18.0 | no newer PyPI release |
| models | q4/Gemma/VAE | unchanged | no download, no deletion |

Rollback: ComfyUI branch `backup/comfyui-0.42.0-0b05cd8`; custom node backup
`generate.py.bak-wp-ltx-fast-01`; pip freeze before/after in `/tmp`.
Runtime details: `docs/REPORTS/WP_LTX_FAST_01_ENVIRONMENT.md`.

## 3. Models / downloads

No new weights were downloaded. Existing cache:
`dgrauet/ltx-2.3-mlx-q4` (int4, group 64, transformer-only), model 2.3.0,
transformer-dev/distilled/distilled-1.1, VAE/audio VAE/vocoder, spatial x1.5/x2,
temporal x2, Gemma 3 12B 4-bit. Cache is ~167 GiB on a 144–154 GiB-free volume;
alternative Q4/RAM-12GB/Granules packs were **not downloaded** (size/approval
constraint) and are **NOT TESTED**.

## 4. Code changes

- `worker/render_profiles.py`: explicit `baseline`, `safe`, `fast`, `quality`,
  `experimental` profiles; fail-closed unknown/invalid combinations.
- `worker/ltx_worker.py`: profile resolution, template node patching, stage/TeaCache
  plumbing, FP16 env guard, provenance fields, JSONL metrics hook.
- `worker/render_metrics.py`: structured per-job JSONL; arbitrary fields/secrets
  dropped; Metal explicitly null from worker process.
- `backend/app/api/shot_schemas.py`, `backend/app/api/shots.py`: optional
  `render_profile` in manual render; immutable payload/idempotency check.
- `backend/app/api/quick_generations.py`: optional profile in Quick payload.
- `comfyui-workflows/ltx23_mlx_q4_i2v.api.json`: stage/TeaCache fields;
  workflow hash `62c7b6e1…` → `e38c9101…`.
- Runtime custom node patch: optional `stage1_steps`, `stage2_steps`,
  `enable_teacache` (backup kept; not upstream).
- `docs/DECISIONS.md` §4.29; tests and reports.

Profile values are intentionally conservative. Default for legacy jobs remains
`baseline`; no automatic production switch.

## 5. Real GPU benchmarks

All direct runs use the same approved start frame, prompt, seed 42, 576×1024,
24 fps, 8k+1 frames. Cold pipeline per process. Times are wall time.

| Run | Steps | Low_ram | Frames | Total | Peak RSS | Peak Metal | Swap Δ | Quality |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 9f smoke | 8+3 | false | 9 | 637.1 s | 4.99 GB | 3.83 GB | +5.34 GB | not representative |
| safe MLX0.32.4 | 8+3 | true | 49 | 308.6 s | 4.82 GB | 9.26 GB | -1.92 GB | stable |
| fast 5+2 | 5+2 | true | 49 | 213.6 s | 3.05 GB | 9.26 GB | -1.06 GB | head/pose drift |
| fast 5+3 | 5+3 | true | 49 | 276.4 s | 3.40 GB | 9.26 GB | +0.40 GB | head/pose drift |
| fast 8+2 | 8+2 | true | 49 | 269.6 s | 3.68 GB | 9.26 GB | -0.13 GB | last-frame distortion |
| fast 8+2 | 8+2 | true | 65 | 339.6 s | 3.61 GB | 10.53 GB | +0.80 GB | not fully reviewed |
| safe MLX0.32.4 | 8+3 | true | 97 | 563.0 s | 4.09 GB | 11.71 GB | -0.18 GB | stable |
| fast MLX0.32.4 | 8+2 | true | 97 | 402.2 s | 4.27 GB | 11.71 GB | +0.26 GB | last-frame distortion |
| **safe updated** | 8+3 | true | 97 | **411.8 s** | 4.45 GB | 11.71 GB | -0.25 GB | **stable** |
| **fast updated** | 8+2 | true | 97 | **330.2 s** | 3.99 GB | 11.71 GB | -0.53 GB | last-frame distortion |
| Comfy old 5+3 | 5+3 | true | 49 | 301.7 s | n/a | 8.63 GB | +5.09 GB | head/pose drift |
| **Comfy updated 8+2** | 8+2 | true | 49 | **195.4 s** | n/a | 8.63 GB | +4.90 GB | last-frame distortion |

Full CSV: `WP_LTX_FAST_01_BENCHMARKS.csv`. Failed baseline rows are included as
**BLOCKED**, not fabricated timings.

## 6. Performance

- Updated safe 8+3 97f: **411.8 s** vs old safe 8+3 97f 563.0 s → **1.37×**
  (26.9% faster).
- Updated fast 8+2 97f: **330.2 s** vs updated safe 411.8 s → **1.25×**
  (19.8% faster); vs old safe 563.0 s → **1.70×** (41.4% faster).
- Original 97f low_ram=false: **NOT MEASURED/BLOCKED**; therefore no speedup
  against a completed original 97f baseline can be honestly calculated.
- ComfyUI 0.47/MLX 0.32.5 49f 8+2: 195.4 s vs old Comfy 49f 5+3 301.7 s, but
  steps differ; not an isolated dependency speedup.
- Time per generated second (97f, 24fps, 4.04 s video):
  safe updated 101.9 s/s; fast updated 81.7 s/s.

## 7. Memory / swap / pressure

- Original 97f low_ram=false: **BLOCKED** at 84% pressure, 10.4 GB swap,
  ~3 GB available before denoise.
- Safe updated 97f peak RSS 4.45 GB, peak Metal 11.71 GB, swap 3.86→3.61 GB.
- Fast updated 97f peak RSS 3.99 GB, peak Metal 11.71 GB, swap 4.42→3.89 GB.
- Low_ram avoids the immediate swap blow-up of the original configuration, but
  **does not reduce model Metal residency**: Metal peak remains ~11.7 GB.
- Updated 97f phase peak Metal (safe / fast), sampled at 0.5 s:
  encode 14.15 / 14.52 GB; stage1 7.19 / 7.19 GB; stage2 6.37 / 6.08 GB;
  VAE decode 11.66 / 11.33 GB. The encode peak exceeds the Metal recommended
  working set transiently; the process survived, but this is a tight-memory
  warning, not proof of a safe margin.
- ComfyUI 49f updated smoke saw minimum 2.58 GB available and 8.48 GB swap peak;
  it completed, but 18 GiB remains tight.
- RSS, Metal allocation and system swap are reported separately; no fabricated
  GPU utilization or ETA. macOS Metal utilization counters were not available.

## 8. Quality

Contact sheets:
`runtime/benchmarks/wp_ltx_fast_01/contact-49f-3way.png`,
`contact-97f-8-2.png`, `contact-97f-updated.png`, `contact-comfy-49f.png`.

- 8+3 safe: cat identity, eyes, fur and framing remain coherent across first,
  middle and last frames; no obvious seam/artifact. **Recommended**.
- 8+2 fast: first/middle are good, but the last frame shows narrowed/distorted
  eyes and muzzle; visible quality regression. **Not production-approved**.
- 5+2 and 5+3: stronger head/pose drift; rejected.
- ComfyUI 8+2 shows the same last-frame distortion as direct 8+2.
- Automatic metrics are not a substitute for human visual approval. No human
  acceptance was obtained in this work package.

## 9. Errors / limitations

- 97f low_ram=false baseline stopped under critical-pressure rule; 49f
  low_ram=false also stopped.
- No two-stage 30+3 run; **QUALITY is NOT GPU-validated**.
- TeaCache: wired through runtime node, but **NOT TESTED** on GPU.
- FP16 (`LTX2_COMPUTE_DTYPE=float16`): guard implemented, **NOT TESTED**.
- LowVRAM/Gemma unload was not isolated from low_ram; **NOT TESTED** separately.
- Alternative Q4/RAM-12GB/Granules packs were not downloaded; **NOT TESTED**.
- ComfyUI AIMDO warning “assuming Nvidia” appeared on macOS; MLX path still
  rendered successfully; unresolved but non-blocking observed warning.
- Runtime custom-node patch is outside Git; deployment requires it and is a gate.
- Worker `model_hash` is the adapter's model directory string, not a SHA-256 of
  every weight file; HF revision/config/quantization are recorded, but full
  weight hashing was not practical (167 GiB cache).
- No production DB schema/queue changes; no production migration.
- `alembic check` production reports target not up to date because the pre-existing
  0012 Quick Generate migration remains unapplied; WP-LTX-FAST-01 adds no new
  migration. This is expected and is not a regression.

## 10. Best configuration / recommendation

| Role | Configuration | Decision |
|---|---|---|
| SAFE | distilled 8+3, low_ram=true, updated runtime | **Recommended candidate** |
| FAST | distilled 8+2, low_ram=true, updated runtime | Faster but quality regression; **hold for human approval** |
| QUALITY | two-stage 30+3, low_ram=true | **NOT VALIDATED** |
| EXPERIMENTAL | two-stage 15+3, low_ram/TeaCache/FP16 | **NOT VALIDATED** |
| baseline default | distilled 8+3, low_ram=false | unchanged; blocked on this 18 GiB machine |

Do not switch production to FAST automatically. First deploy SAFE as an explicit
profile, run one real approved shot, and obtain human visual approval.

## 11. GO / NO-GO

| Target | Status |
|---|---|
| Real GPU inference / instrumentation | **GO** |
| SAFE 8+3 low_ram candidate for extended validation | **GO** |
| FAST 8+2 production use | **NO-GO** until human quality approval |
| QUALITY/TeaCache/FP16 production use | **NO-GO — NOT TESTED** |
| Automatic production profile switch | **NO-GO** |
| True Extend | **NO-GO** (out of scope) |

## 12. Required final numbers

- Original 97f render time: **NOT MEASURED** — blocked by memory pressure.
- Best measured new 97f: **330.2 s** (fast 8+2), but quality regression.
- Safe measured new 97f: **411.8 s**, quality stable.
- Speedup vs safe 97f: **1.25×** (fast) and **1.37×** (updated safe vs old safe).
- Peak RSS change fast vs safe: **4.45 → 3.99 GB (−0.46 GB)**; Metal peak unchanged.
- Swap change (fast 97f): **−0.53 GB** during the run (before 4.42 → after 3.89 GB).
- Recommended mode: **SAFE distilled 8+3 low_ram=true** on ComfyUI 0.47.0 +
  MLX 0.32.5; FAST only after human quality approval.

## 13. Artifacts

- `docs/REPORTS/WP_LTX_FAST_01_BASELINE_ENV.md`
- `docs/REPORTS/WP_LTX_FAST_01_ENVIRONMENT.md`
- `docs/REPORTS/WP_LTX_FAST_01_BENCHMARKS.csv`
- `docs/REPORTS/WP_LTX_FAST_01_TEST_RESULTS.md`
- `docs/REPORTS/WP_LTX_FAST_01_RECOMMENDATIONS.md`
- `docs/REPORTS/WP_LTX_FAST_01_REPORT.md`
- Logs: `runtime/logs/benchmarks/wp_ltx_fast_01/`
- Videos/contact sheets: `runtime/benchmarks/wp_ltx_fast_01/`
