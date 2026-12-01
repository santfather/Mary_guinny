# WP-LTX-ACCEL-06 — ADVANCED MLX ACCELERATION REPORT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-accel-06` from COMPUTE-05
> `443aef3`. **Hardware:** M3 Pro, 18 GiB, macOS 27.2.1. **No production default
> change, migration, push or merge.**

## A. Executive summary

**No additional acceleration beyond the established BF16 path was verified.**

- Clean BF16 direct 97f: **348.4 s** (stage 1 **135.8 s**, stage 2 **175.8 s**,
  VAE **34.6 s**).
- Clean BF16 49f: **196.4 s**.
- BF16 + VAE budget 12 GB 49f: **195.8 s** (+0.3%, output changed) → rejected.
- Supplied ComfyUI BF16 baseline: **360.7 s** (COMPUTE-05, not clean-rerun here).
- **Target 340 s NOT MET**; clean direct is 8.4 s above it.
- No prefetch, selective-precision, transformer-cache, or Stage-1-reuse code was
  integrated.

**Measurement integrity note:** a stale BF16+VAE-budget screen was found still
alive after earlier runs; it was stopped before the final clean BF16 49/97
controls. The clean 97f (348.4 s) supersedes the earlier 354.1 s value for
comparison. The prior ComfyUI BF16 360.7 s was not rerun cleanly.

## B. External research

| Method / source | Compatible with LTX-2.3 MLX Q4? | Constraint | Decision |
|---|---|---|---|
| [coeyai/ltx-2-mlx-speed-study](https://github.com/coeyai/ltx-2-mlx-speed-study) | Partly | M3 Max 64 GB, LTX 2.5 q8; memory/VAE/stage reuse; sparse attention only ~10–20% of block; lower precision not faster | Use only stage-reuse idea; no code copy |
| [Lightricks/LTX-Desktop#191](https://github.com/Lightricks/LTX-Desktop/issues/191) | No direct | PyTorch MPS Conv3d fallback + GIL-held `safetensors` reads; MLX path is different | Not applicable to MLX; no pread patch |
| [EasyCache](https://github.com/H-EmbodVis/EasyCache) | No | PyTorch video diffusion, many steps; runtime-adaptive residual caching | Not safe for 8+3 distilled without quality change |
| [D2Cache](https://github.com/gaogaobaibai/D2Cache) | No | PyTorch/CUDA, second-order delta caching | Not portable; no MLX implementation |
| [BWCache](https://github.com/hsc113/BWCache) | No | PyTorch/CUDA, block-wise reuse across timesteps | Schedule too short; memory/cache unproven |
| [ScalingCache](https://github.com/KlingAIResearch/ScalingCache) | No | PyTorch, ~50-step schedules; precomputed coefficients | Not applicable to 8+3 |
| [dgrauet/ltx-2-mlx](https://github.com/dgrauet/ltx-2-mlx) | Yes | Installed 0.18.0: BF16, low_ram, stage reuse, VAE tiling | Baseline; no new kernel |

No CUDA/PyTorch implementation was copied.

## C. Streaming / prefetch

- Actual streaming: `BlockStreamer` keeps an mmap'd `mx.load` dict, binds one
  block, uses `mx.compile` and per-block eval; MLX has a single command queue,
  no CUDA-style streams/events.
- No measured GPU-idle window was established between blocks. The external
  LTX-Desktop GIL finding applies to PyTorch `safetensors` + Python threads, not
  to MLX `mx.load`/C++ eval; no evidence justified a prefetch PoC.
- A one-block prefetch would require a new thread/weight lifetime and could
  increase peak memory; not attempted without evidence.
- **Decision:** no prefetch implementation; no negative performance claim beyond
  “not demonstrated”.

## D. Selective precision

- BF16-all is the established baseline; FP16 is rejected (577.7 s, +4.48 GB
  swap).
- Selective BF16/FP32 per stage or per FFN/attention would require patching
  `DistilledPipeline`/`LTXModel.set_compute_dtype`, which currently applies to
  all blocks. No such code was added.
- No selective configuration was shown to beat BF16-all; the 49f BF16 control
  already has the full attention+FFN speedup.
- **Decision:** not implemented; no claim of quality/speed trade-off.

## E. Transformer caching

- Schedule is **8 stage-1 steps + 3 stage-2 steps**; Stage 2 has 7 488 tokens.
- External LTX speed study explicitly found TeaCache/residual reuse changes the
  clip for distilled sampling; caching is a quality-changing experiment.
- Feature cache size is nontrivial (48 blocks × 7 488 × 4 096 × 2 bytes ≈ 2.9 GB
  per full activation set); 18 GiB and `low_ram=true` leave no safe budget.
- No activation-similarity feasibility run was performed because the external
  evidence already rules out a safe 8+3 reuse path without a quality experiment.
- **Decision:** no cache; not production-safe.

## F. Stage reuse

- Upstream supports `return_stage1=True` / `stage1=` and documents a bit-identical
  Stage-2 continuation; an external study reports 18–20% less for preview→finish
  than two full renders.
- It **does not accelerate the first full 97f render**; it needs a persisted
  Stage-1 latent (~0.4 MB) and compatibility checks (prompt/seed/checkpoint).
- No new storage/API was added. **Decision:** feasible, not integrated; future
  preview/final workflow only.

## G. Benchmarks

| Backend | Configuration | Time | Speedup | Peak Metal | Swap | Quality | Status |
|---|---|---:|---:|---:|---|---|---|
| direct | BF16 clean 97f | **348.4 s** | 1.035× vs 360.7 Comfy baseline | 11.71 GB | +0.40 GB | PASS visual/HUMAN | CONTROL |
| direct | BF16 clean 49f | 196.4 s | 1.139× vs FP32 223.6 | 9.26 GB | −0.95 GB | PASS visual/HUMAN | CONTROL |
| direct | BF16 + VAE12 49f | 195.8 s | 1.003× vs BF16 49 | 10.05 GB | −1.03 GB | output changed | NO GAIN |
| ComfyUI | BF16 97f (prior) | 360.7 s | 1.000 | 10.90 GB VAE | min 2.78 / peak 8.09 GB | PASS visual/HUMAN | HISTORICAL BASELINE |
| direct | FP32 97f | 424.3 s | 0.821× | 11.71 GB | −0.85 GB | PASS | HISTORICAL |
| ComfyUI | FP32 97f | 425.7 s | 0.819× | 10.90 GB VAE | min 2.07 / peak 7.29 GB | PASS | HISTORICAL |
| ComfyUI | BF16 sequential 49f (prior) | 200.6 s | 1.150× vs 230.7 | 8.63 GB VAE | min 2.77 / peak 6.42 GB | PASS visual/HUMAN | HISTORICAL |
| direct | FP16 | 577.7 s | 0.603× | 11.71 GB | +4.48 GB | NOT REVIEWED | REJECTED |
| direct | FAST 8+2 | 330.2 s | 1.055× | 11.71 GB | −0.53 GB | **FAIL** | REJECTED |

Q4 microbench at Stage-2 shapes: QKV 0.1685 s, FFN 0.4934 s, attention 0.2904 s
per block; QKV fusion 0.1663 s (1.3%, not integrated).

## H. Quality

- BF16 output (COMPUTE-05): PSNR **25.22 dB**, SSIM **0.872** against the
  FP32-internal baseline; no NaN/Inf; contact sheets coherent.
- **PASS visual / HUMAN REVIEW REQUIRED**; BF16 is not production-approved.
- BF16 + VAE budget 12 changes tiled output; not reviewed.
- No new visual result was produced by ACCEL-06; quality artifacts remain from
  COMPUTE-05.

## I. Memory

- Clean BF16 97f: Metal **11.71 GB**, RSS 3.02 GB (2 s sampling), swap +0.40 GB.
- Clean BF16 49f: Metal 9.26 GB, RSS 5.87 GB, swap −0.95 GB.
- BF16+VAE12 49f: Metal **10.05 GB**, RSS 5.48 GB, swap −1.03 GB.
- Prior BF16 ComfyUI: min 2.78 GB, swap peak 8.09 GB.
- No memory improvement was adopted; `low_ram=true` retained; no concurrent jobs.
- Swap used is not swap I/O; I/O bytes were not available.

## J. Code changes

**ACCEL-06 changed no production code and added no runtime patch.**

- New reports: 3 required files.
- New classes/functions/dependencies: **0**.
- The BF16 profile is from COMPUTE-05; it was not modified here.
- Experimental candidates were not left active.
- No custom Metal kernels, scheduler, queue, storage, backend, or API endpoint.

## K. Tests

ACCEL-06 has no code changes, so existing regression results apply:

| Suite | Result |
|---|---|
| Backend | **416 passed** |
| Root | **138 passed** |
| UI unit | **14 passed** |
| Browser E2E Stage 5 + 6F | **2 passed** |
| UI build / TypeScript | **PASS** |
| `make verify` | **PASS** |
| ComfyUI BF16 real render | PASS |
| Q4/attention microbench | PASS |

No browser rerun was required; UI was not changed. Production remains on
`0011_mouth_calibrations`; no migration.

## L. Production readiness

| Target | Decision |
|---|---|
| BF16 explicit profile | **GO for controlled validation only** (human review pending) |
| Additional ACCEL-06 optimization | **NO-GO — none verified** |
| Target 340 s | **NO-GO — 348.4 direct / 360.7 Comfy** |
| Prefetch | **NO-GO — no evidence** |
| Selective precision | **NOT IMPLEMENTED / NOT PROVEN** |
| Transformer caching | **NO-GO — quality/schedule incompatible** |
| Stage-1 reuse | **DEFERRED — preview/final only** |
| Automatic default switch | **NO-GO** |

## M. Next opportunities

1. Cleanly rerun ComfyUI BF16 97f if a production-grade Comfy number is needed;
   the 360.7 s value predates the stale-process discovery.
2. Human-review BF16 output before enabling the opt-in profile.
3. Prototype upstream Stage-1 reuse for preview→finish only; it cannot improve
   the first full render.
4. Do not pursue custom kernels/caching on 8+3 without a new profiling result;
   external data and our microbench bound the gain.

## Final answer data

- Main bottleneck: Q4 FFN + attention + QKV at 7 488 Stage-2 tokens; no broken
  kernel.
- Kernels: `mx.quantized_matmul` int4/g64; `mx.fast.scaled_dot_product_attention`;
  compiled streaming blocks.
- Additional optimization: **none**.
- Stage 2: 175.8 s BF16 clean (prior 180.1).
- Full SAFE 97f: **348.4 s** clean direct; Comfy baseline **360.7 s**.
- Memory: 11.71 GB peak, no growth; swap +0.40 GB.
- Quality: PSNR 25.22 / SSIM 0.872; human review required.
- Tests: existing 416/138/14/2 + build; no new code.
- Saved: 3 reports only; BF16 remains opt-in.
- Remaining: target 340, clean Comfy number, BF16 approval, Stage-1 reuse,
  worker-queue/3-job endurance.
