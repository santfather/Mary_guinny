# WP-LTX-COMPUTE-05 — COMPUTE / Q4 / ATTENTION / TRANSFORMER REPORT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-compute-05` from
> UPSTREAM-04 `b01b115`. **Hardware:** M3 Pro, 18 GiB, macOS 27.2.1.
> **No production default change, migration, series run, push or merge.**

## A. Executive summary

**Confirmed optimization: BF16 internal attention/FFN compute.**

- Direct 97f SAFE: **354.1 s** vs **424.3 s** FP32-internal = **1.198×**
  (**16.5% faster**).
- ComfyUI 97f SAFE: **360.7 s** vs **425.7 s** = **1.180×** (**15.3% faster**).
- Stage 2: **180.1 s** vs 223.4 s; Stage 1: **136.3 s** vs 162.7 s.
- Peak Metal remains **11.71 GB**; swap does not grow.
- Sequential BF16 49f: **200.6 s** vs 230.7 s non-BF16, no memory accumulation.

Caveat: BF16 changes numerical output (PSNR 25.22 dB / SSIM 0.872 against the
FP32-internal baseline). Contact sheets are coherent, but **HUMAN REVIEW
REQUIRED**. It is an opt-in profile, not production default.

**Target <350 s is NOT MET** (354.1/360.7; short by 4–11 s). No quality-changing
shortcut was taken.

## B. Computational profile

Actual path: ComfyUI → `LTX2MLXGenerate` → `DistilledPipeline` → 48
`BasicAVTransformerBlock` → `Attention`/`FeedForward` (Q4 `QuantizedLinear`) →
VAE tiled decode.

Synthetic Q4 microbench at real token shapes (median of 3 warm runs):

| N (video tokens) | QKV ×3 | QKV fused | FFN | Attention |
|---:|---:|---:|---:|---:|
| 1,872 (Stage 1) | 0.0419 s | 0.0432 s | 0.1218 s | 0.0157 s |
| 7,488 (Stage 2) | **0.1685 s** | 0.1663 s | **0.4934 s** | **0.2904 s** |

At Stage 2, a block’s three dominant kernels total **0.952 s**; ×48 blocks ≈
**45.7 s/step**, ×3 steps ≈ **137 s**. Actual BF16 Stage 2 is **180.1 s**; the
remaining ~43 s is text/AV cross-attention, audio path, norms, streaming and
graph overhead. Stage 2 is not explained by one broken kernel.

The 3-step/8-step asymmetry is primarily **4× token count** (7,488 vs 1,872):
FFN/QKV scale ~4× and attention ~16×. Stage 2 per-step is **60.0 s** vs Stage 1
**17.0 s** (3.5×), consistent with compute scaling plus fixed/streaming work.

## C. Bottleneck classification

- **Compute:** Q4 FFN is the largest single component (~0.493 s/block), then
  attention (~0.290 s), then QKV (~0.169 s).
- **Attention:** already uses `mx.fast.scaled_dot_product_attention`; no extra
  materialization or better compatible kernel was found.
- **Q4 matmul:** `QuantizedLinear` uses `mx.quantized_matmul` with int4/g64,
  transpose=True; no dequantization path or custom fallback was found.
- **QKV fusion:** concatenating three projections measured 0.1663 vs 0.1685 s
  (~1.3%, within noise); not integrated.
- **Streaming/memory:** `low_ram=true` uses compiled block streaming and per-block
  eval; Stage 2 is not disk-I/O-only.
- **Synchronization:** `LTX2_DIT_EVAL_EVERY=8` is the upstream watchdog-safe
  default; 16 was byte-identical and no faster. No aggressive eval change.

## D. Experiments

| Hypothesis | Result | Decision |
|---|---|---|
| BF16 internals | 49f 198.8 vs 223.6; 97f 354.1 vs 424.3; Comfy 360.7 vs 425.7 | **ADOPTED opt-in** |
| FP16 internals | historical 577.7 s, +4.48 GB swap | rejected |
| DIT eval 16 | 223.5 vs 223.6; identical output | rejected |
| AdaLN dedupe/lazy off | 223.4 vs 223.6; identical | rejected |
| VAE keep-cache | 224.3; identical output | rejected |
| VAE budget 12 GB | 221.3; output changed, peak +0.79 GB | not adopted |
| SOL-TAU | 217.7; byte-identical output, no stage gain | no effect |
| QKV fusion | 0.1663 vs 0.1685 s/block | insufficient; not integrated |
| Custom Metal attention/FFN | no profiling evidence | not implemented |
| Native MLX | controlled parity in EXEC-03 | not integrated |
| FAST 8+2 | 330.2 s but facial last-frame failure | rejected |
| Two-stage/TeaCache | not tested; quality/memory risk | NOT TESTED |
| Three-job/worker queue | not tested | NOT TESTED |

## E. Implemented optimization

Added explicit **`bf16` render profile**:

- `worker/render_profiles.py`: distilled 8+3, low_ram=true, bfloat16 internals.
- API schema literals for shot render and Quick Generate.
- Worker requires the ComfyUI process to run with
  `LTX2_COMPUTE_DTYPE=bfloat16`; otherwise it fails closed with
  `compute_dtype_not_configured`.
- Default remains `baseline`; no automatic switch; ComfyUI fallback unchanged.
- No custom kernel, no second backend, no scheduler/queue/storage change.

Why BF16 is valid: it is the upstream PyTorch precision for attention/FFN; the
residual stream and AdaLN remain float32. It is not the rejected FP16 path.

## F. Numerical correctness

- No NaN/Inf or MP4/ffprobe failure.
- BF16 vs FP32-internal baseline at 97f:
  - **PSNR 25.22 dB**
  - **SSIM 0.872**
  - output differs, as expected from BF16 rounding.
- Baseline/DIT16/AdaLN/VAE-cache/SOL videos were byte-identical; only BF16 and
  VAE-budget12 changed output.
- BF16 contact sheet is visually coherent; human approval is still required.

## G. GPU benchmarks

| Backend | Configuration | Time | Speedup | Peak Metal | Swap | Quality | Status |
|---|---|---:|---:|---:|---|---|---|
| direct | FP32 baseline 97f | 424.3 s | 1.00× | 11.71 GB | −0.85 GB | PASS visual | control |
| direct | **BF16 97f** | **354.1 s** | **1.198×** | 11.71 GB | −0.03 GB | PASS visual/HUMAN | **NEW** |
| ComfyUI | FP32 baseline 97f | 425.7 s | 1.00× | 10.90 GB VAE | min 2.07 / peak 7.29 GB | PASS visual | control |
| ComfyUI | **BF16 97f** | **360.7 s** | **1.180×** | 10.90 GB VAE | min 2.78 / peak 8.09 GB | PASS visual/HUMAN | **NEW** |
| ComfyUI | BF16 sequential 49f | **200.6 s** | 1.150× vs 230.7 | 8.63 GB VAE | min 2.77 / peak 6.42 GB | PASS visual/HUMAN | PASS |
| direct | BF16 49f | 198.8 s | 1.124× vs 223.6 | 9.26 GB | +1.64 GB | PASS visual/HUMAN | PASS |
| direct | historical SAFE 97f | 411.8 s | historical | 11.71 GB | −0.25 GB | PASS | historical |
| ComfyUI | historical SAFE 97f | 602.4 s | historical | 10.90 GB VAE | min 1.23 / peak 10.74 GB | PASS | historical pressure |
| direct | FAST 8+2 | 330.2 s | historical | 11.71 GB | −0.53 GB | **FAIL** | rejected |
| direct | FP16 | 577.7 s | historical | 11.71 GB | +4.48 GB | NOT REVIEWED | rejected |

Full CSV: `WP_LTX_COMPUTE_05_BENCHMARKS.csv`.

## H. Quality

- Contact: `runtime/benchmarks/wp_ltx_exec_03/contact-bf16-97.png`.
- BF16 preserves cat identity, face shape, eyes, fur, background and composition
  in first/middle/last frames; no obvious seam or NaN.
- Output is **not bit-identical** to FP32-internal baseline; PSNR/SSIM above.
- Status: **PASS visual / HUMAN REVIEW REQUIRED**.
- FAST 8+2 remains **FAIL**; no production approval for BF16 until human review.

## I. Tests

| Suite | Result |
|---|---|
| Backend | **416 passed** |
| Root | **138 passed** |
| UI unit | **14 passed** |
| Browser E2E Stage 5 + 6F | **2 passed** |
| UI build / TypeScript | **PASS**, 416.67 kB |
| `make verify` | **PASS** |
| ComfyUI startup / object_info | PASS |
| Runtime patch | PASS / unchanged |
| Real GPU renders | PASS |
| Q4/attention microbench | PASS |

No UI code changed; existing browser results remain applicable and were re-run.
`alembic check` production still reports pre-existing 0012 as unapplied; no new
migration.

## J. Code complexity

| Metric | Count |
|---|---:|
| Modified production files | **3** (`worker/render_profiles.py`, `shot_schemas.py`, `quick_generations.py`) |
| New files | **3** (required reports) |
| Deleted files | **0** |
| Added lines (tracked) | **+41** (including tests/DECISIONS) |
| Deleted lines | **−2** |
| New dependencies | **0** |
| New classes | **0** |
| New functions | **0** production |

Reused existing pipeline, worker, profiles, metrics, ComfyUI node/workflow,
runtime patch and benchmark harness. No custom Metal kernel, no native backend,
no scheduler/queue/storage change.

## K. Remaining opportunities

- BF16 is the only confirmed safe gain; target remains 4–11 s above 350 s.
- Stage 2 ~180 s BF16; a measured next step is profiling cross-attention/AV/audio
  within the remaining ~43 s, but no upstream flag exposed a win.
- Two-stage/TeaCache and sparse attention change quality or are untested; not
  appropriate for SAFE without human approval.
- Worker-queue execution and three-job endurance remain untested.
- Combined BF16 + VAE budget12 was not tested; VAE output changes and benefit is
  only ~1%, so not promoted.

## L. Production readiness

| Target | Decision |
|---|---|
| BF16 explicit profile | **GO for controlled validation only** |
| BF16 automatic/default | **NO-GO until human approval** |
| Target <350 s | **NO-GO — 354.1/360.7** |
| FAST 8+2 | **NO-GO — quality failure** |
| FP16 | **NO-GO — regression** |
| Native MLX | **NO-GO — parity** |
| Three-job/worker queue | **NOT TESTED** |

## Final summary

1. **Main bottleneck:** Q4 FFN + attention + QKV, scaled by 4× Stage-2 tokens;
   no single defective kernel.
2. **Kernels:** `mx.quantized_matmul` int4/g64, fused
   `mx.fast.scaled_dot_product_attention`, compiled streaming blocks.
3. **Optimization:** BF16 attention/FFN internals, opt-in profile.
4. **Stage 2:** 223.4 → **180.1 s**.
5. **Full SAFE 97f:** 424.3 → **354.1 s** direct; 425.7 → **360.7 s** ComfyUI.
6. **Memory:** peak Metal unchanged 11.71 GB; no swap growth; Comfy min 2.78 GB.
7. **Output:** numerically changed (PSNR 25.22/SSIM 0.872); visual PASS / human review.
8. **Tests:** 416 backend, 138 root, 14 UI, 2 browser, build, make verify.
9. **Saved:** BF16 opt-in profile + API/test plumbing; default unchanged.
10. **Remaining:** target 350, human approval, worker-queue assessment, three-job endurance.
