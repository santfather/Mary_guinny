# WP-LTX-MEM-02 — LTX-2.3 MLX MEMORY / SPEED / STABILITY REPORT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-mem-02`.
> **Hardware:** MacBook Pro M3 Pro, 18 GiB unified memory, macOS 27.2.1.
> **Safety:** no production migration, no series queue, no model deletion, no
> parallel GPU jobs. Production DB/queue unchanged.

## A. Summary

- **The <350 s quality-preserving target was NOT met.**
- The production ComfyUI SAFE 8+3 97f path measured **602.4 s**, with minimum
  available memory **1.23 GB** and swap peak **10.74 GB**.
- The direct native-MLX SAFE 8+3 path remains **411.8 s**; no new direct SAFE
  improvement over WP-LTX-FAST-01 was proven under the current memory state.
- FAST 8+2 remains **330.2 s**, but its last frame has facial distortion; it is
  not production-approved.
- FP16 is a regression: **577.7 s**, +4.48 GB swap, VAE decode 106 s.
- Gemma and transformer lifecycle is already optimized upstream (Gemma is freed
  before DiT load; DiT is freed before VAE decode). No duplicate cleanup was
  added.
- The runtime custom-node patch is now **reproducible in the repository**
  (`scripts/apply_ltx_runtime_patch.py`, dry-run/idempotent/rollback/version
  check tests).

**Production readiness: NO-GO** for the target mode; **SAFE remains the only
viable candidate**, and only after human quality approval.

## B. Runtime (verified current)

| Component | State |
|---|---|
| ComfyUI | **0.47.0**, `4ff9e8438fef74e5953a852e9ce22b738f0c837a` |
| frontend / templates / docs / kitchen | 1.59.15 / 0.11.123 / 0.5.18 / 0.2.42 |
| MLX / mlx-metal | **0.32.5 / 0.32.5** |
| custom node | `tanis2000/comfyui-ltx2-mlx` 0.2.1, `d38b63ab…` |
| ltx-pipelines-mlx / core | 0.18.0 / 0.18.0 |
| model | `dgrauet/ltx-2.3-mlx-q4`, 2.3.0, int4 g64 |
| workflow hash | `e38c9101…` (old `62c7b6e1…`) |

Runtime patch backup: `generate.py.bak-wp-ltx-fast-01`; ComfyUI rollback branch
`backup/comfyui-0.42.0-0b05cd8`. No dependency update was made in MEM-02.

## C. Code changes (minimal)

Modified:
- `worker/render_profiles.py` — explicit `MARY_LTX_DEFAULT_PROFILE` selection;
  missing value defaults to `baseline`; unknown value fails closed.
- `tests/test_render_profiles.py` — env default test.

New:
- `scripts/apply_ltx_runtime_patch.py` — pinned upstream commit, dry-run,
  idempotent apply, rollback, workflow field check, atomic write.
- `tests/test_ltx_runtime_patch.py` — patch/idempotency/rollback/partial-unknown
  tests.
- `docs/REPORTS/WP_LTX_MEM_02_REPORT.md`
- `docs/REPORTS/WP_LTX_MEM_02_BENCHMARKS.csv`
- `docs/REPORTS/WP_LTX_MEM_02_RECOMMENDATIONS.md`

No new scheduler, queue, model manager, renderer, logging system or dependency.
No production API/DB contract change in this package.

## D. Memory by lifecycle

Upstream behavior verified in `ltx_pipelines_mlx`:
- `DistilledPipeline._stage1`: after prompt encoding, `prompt_encoder.free()` and
  `aggressive_cleanup()` run **before** `self.load()`/DiT denoising.
- `_decode_and_save_video`: with `low_memory=True`, `self.dit = None`,
  `_loaded=False`, `aggressive_cleanup()` run **before** VAE decode.
- VAE uses the existing automatic tiled-decode ladder; no custom tiling was
  introduced.

Direct SAFE 97f sampled peaks (0.5 s):

| Phase | Peak Metal | Peak RSS |
|---|---:|---:|
| Prompt encode (Gemma) | **14.15 GB** | 3.78 GB |
| Stage 1 denoise | 7.19 GB | 4.45 GB |
| Stage 2 denoise | 6.37 GB | 2.21 GB |
| VAE decode | **11.66 GB** | 1.17 GB |
| Overall peak | **11.71 GB** | — |

The encode phase temporarily exceeds the 13.3 GiB Metal recommended working set.
`low_ram=true` avoids the low_ram=false swap blow-up, but does not reduce the
Metal model residency peak. No measured safe reduction below 11.7 GB was found.

## E. Optimizations: attempted / rejected

| Attempt | Result |
|---|---|
| Gemma unload added manually | **Not needed**; already upstream before DiT load |
| Separate encoder process | **Rejected**: moves the peak, does not remove it; architecture cost |
| DiT release before VAE | **Already upstream** under `low_memory=True` |
| VAE tiling | **Already automatic**; no new tuning proved beneficial |
| FP16 `LTX2_COMPUTE_DTYPE=float16` | **REJECTED**: 577.7 s, +4.48 GB swap, VAE 106 s |
| FAST 8+2 | **REJECTED for production**: last-frame facial distortion |
| 6+3 | **Not recommended**: repeated 49f runs 394.6/400.7 s under pressure, no evidence of target gain or quality pass |
| 5+2 / 5+3 | **REJECTED**: head/pose drift |
| Two-stage / TeaCache | **NOT TESTED** (memory/time gate) |
| Native MLX | **Investigated**; direct 411.8 s vs Comfy 602.4 s, but not integrated |
| Sequential two-job test | **NOT TESTED** under current memory pressure |

## F. Real GPU benchmarks

All use approved shot `2cd6feb3-f596-41f9-8470-2abb5e944ff0`, start artifact
`3f0d2a9b…`, SHA `e63b10ee…`, prompt, 576×1024, 24 fps, seed 42.

| Configuration | Time | Speedup vs SAFE | Peak Metal | Peak RSS | Swap I/O | Quality | Status |
|---|---:|---:|---:|---:|---:|---|---|
| SAFE direct 97f 8+3 | 411.8 s | 1.00× | 11.71 GB | 4.45 GB | before 3.86 → after 3.61 GB | PASS visual | reference |
| SAFE ComfyUI 97f 8+3 | **602.4 s** | **0.68×** | 10.90 GB VAE peak | NOT MEASURED | min avail 1.23 GB; swap peak 10.74 GB | PASS visual (contact) | production path |
| SAFE FP16 97f | 577.7 s | 0.71× | 11.71 GB | 3.42 GB | 2.84 → 7.31 GB (+4.48) | NOT REVIEWED | REJECTED |
| FAST 8+2 97f | 330.2 s | 1.25× | 11.71 GB | 3.99 GB | 4.42 → 3.89 GB (−0.53) | **FAIL** last frame | REJECTED |
| 6+3 49f repeat A | 400.7 s | N/A | 9.26 GB | 3.57 GB | +1.50 GB | NOT REVIEWED | NOT RECOMMENDED |
| 6+3 49f repeat B | 394.6 s | N/A | 9.26 GB | 3.68 GB | +1.21 GB | NOT REVIEWED | NOT RECOMMENDED |
| Original 97f low_ram=false | **BLOCKED** | N/A | NOT MEASURED | NOT MEASURED | swap 0.57→10.44 GB | NOT REVIEWED | BLOCKED |

`Speedup vs SAFE` uses 411.8 s; ComfyUI has server overhead and is **slower**.
No original 97f low_ram=false time exists; no fabricated speedup is claimed.

### ComfyUI detail

- Prompt encode 22.7 s; stage1 8 forwards ≈ 275 s (34.4 s/forward); stage2 3
  forwards ≈ 269 s (89.6 s/forward); VAE 40.7 s; prompt total **598.5 s**.
- Peak Metal at VAE 10.90 GB; minimum available 1.23 GB; swap peak 10.74 GB.
- This is a real production-path warning, not a benchmark artifact.

### FP16 detail

- Prompt encode 11.5 s; stage1 183.6 s; stage2 285.5 s; VAE **106.1 s**; total
  577.7 s.
- Swap 2.84→7.31 GB; peak RSS 3.42 GB; peak Metal 11.71 GB.
- Compute dtype env was actually set (`compute_dtype_env=float16`); this is not a
  no-op test.

## G. Quality

Contact sheet:
`runtime/benchmarks/wp_ltx_mem_02/contact-97f-safe-fast-comfy.png`

- SAFE direct and ComfyUI: coherent face, eyes, fur, composition and stable
  background; no obvious seam. **PASS (HUMAN REVIEW REQUIRED)**.
- FAST 8+2: last frame shows squashed/narrowed eyes and muzzle distortion.
  **FAIL**.
- 6+3 and FP16 outputs: **NOT REVIEWED**; no claim.
- No human visual approval was obtained; no profile is marked production-ready.

## H. Tests

| Suite | Result |
|---|---|
| Backend | **415 passed** |
| Root | **138 passed** |
| UI unit | **14 passed** |
| Browser E2E Stage 5 + 6F | **2 passed** |
| UI build / TypeScript | **PASS**, 416.67 kB JS |
| `make verify` | **PASS** |
| Runtime patch tests | **4 passed** |
| Runtime patch check | **idempotent: already patched** |
| ComfyUI startup / object_info | PASS, 13 required inputs |
| Real GPU smoke/render | PASS |
| Sequential two jobs | **NOT TESTED** |

`alembic check` production still reports the pre-existing 0012 Quick Generate
migration as unapplied; MEM-02 adds no migration.

## I. Production readiness

| Target | Decision |
|---|---|
| SAFE 8+3 quality-preserving candidate | **GO for controlled validation only** |
| Target <350 s | **NO-GO — NOT MET** |
| FAST 8+2 | **NO-GO** until visual approval |
| FP16 | **NO-GO** |
| 6+3 | **NO-GO — no evidence** |
| Two-stage / TeaCache | **NO-GO — NOT TESTED** |
| Native MLX production switch | **NO-GO — research prototype only** |
| Default production profile switch | **NO-GO** |

## J. Remaining risks

- ComfyUI production path uses ~600 s and drives swap to ~10.7 GB on this
  machine; the native direct path is materially faster but is not integrated.
- Encode memory peak (~14.2 GB) exceeds the Metal recommended working set; the
  process survives but the margin is unsafe under other load.
- Measurements are sensitive to macOS memory pressure and repeated GPU runs; the
  same 49f 6+3 config produced 394.6–400.7 s.
- FP16 and 6+3 outputs were not visually reviewed; two-stage/TeaCache and
  sequential-job behavior are not tested.
- Runtime patch remains a dependency patch and must be deployed with the
  workflow; the script makes it reproducible but does not update upstream.
- No production migration or queue changes were made.

## K. Artifacts

- [Benchmarks CSV](WP_LTX_MEM_02_BENCHMARKS.csv)
- [Recommendations](WP_LTX_MEM_02_RECOMMENDATIONS.md)
- [WP-LTX-FAST-01 environment/report](WP_LTX_FAST_01_REPORT.md)
- Logs: `runtime/logs/benchmarks/wp_ltx_mem_02/`
- Videos: `runtime/benchmarks/wp_ltx_mem_02/videos/`
- Contact: `runtime/benchmarks/wp_ltx_mem_02/contact-97f-safe-fast-comfy.png`
- Runtime patch: `scripts/apply_ltx_runtime_patch.py`

## Complexity control

| Metric | Count |
|---|---:|
| Modified tracked files | **2** (`worker/render_profiles.py`, `tests/test_render_profiles.py`) |
| New files | **5** (runtime patch script/test, 3 required MEM reports) |
| Deleted files | **0** |
| New dependencies | **0** |
| New classes | **0** |
| New functions | ~6 (patch helpers/main + env default) |
| Added lines | **+12 tracked / +512 new files** (reports included) |
| Deleted lines | **−1 tracked** |

Reuse: existing `render_profiles`, `render_metrics`, benchmark harness, upstream
MLX pipeline, worker/API/queue, ComfyUI custom node. No new scheduler, renderer,
storage or monitoring framework. The only architecture expansion is the
reproducible runtime patch script and an explicit default-profile env selection.

## Final required numbers

- SAFE baseline: **411.8 s**.
- New SAFE: **602.4 s via ComfyUI production path; 411.8 s direct native (no gain)**.
- Speedup: **0.68× ComfyUI path; 1.00× direct**; target <350 s **NOT MET**.
- Peak Metal: SAFE **11.71 GB**; ComfyUI VAE peak **10.90 GB**; encode sampled
  **~14.15 GB**.
- Peak RSS: SAFE **4.45 GB**; FP16 **3.42 GB**.
- Swap: SAFE direct −0.25 GB during run; ComfyUI peak 10.74 GB, minimum available
  1.23 GB; FP16 +4.48 GB.
- Quality: SAFE **PASS / HUMAN REVIEW REQUIRED**; FAST **FAIL**; FP16/6+3
  **NOT REVIEWED**.
- Production readiness: **NO-GO** for target/FAST/FP16/two-stage; SAFE only for
  controlled validation.

**STOP — no merge, push, production migration or default switch.**
