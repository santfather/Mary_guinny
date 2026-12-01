# WP-LTX-COMPUTE-05 — RECOMMENDATIONS

## Confirmed optimization

**Use BF16 internal compute as an explicit opt-in profile only.**

- `render_profile="bf16"` (distilled 8+3, low_ram=true).
- ComfyUI must be launched with `LTX2_COMPUTE_DTYPE=bfloat16`; the worker fails
  closed otherwise.
- Measured 97f: direct **354.1 s** vs **424.3 s** (1.198×); ComfyUI **360.7 s**
  vs **425.7 s** (1.180×).
- Stage 2: **180.1 s** vs 223.4 s; stage 1: 136.3 s vs 162.7 s.
- Peak Metal unchanged at 11.71 GB; swap did not grow.
- A sequential 49f BF16 job took **200.6 s** vs 230.7 s non-BF16, with no
  slowdown/memory accumulation.

**This is not production-approved yet.** Output differs from the FP32-internal
baseline: PSNR 25.22 dB / SSIM 0.872; contact sheets look coherent, but
**HUMAN REVIEW REQUIRED**. The default remains `baseline`.

## Rejected / not useful

- FP16: historical regression; do not use.
- FAST 8+2: facial last-frame failure.
- DIT eval 16, AdaLN off, VAE keep-cache, SOL-TAU: no gain/byte-identical.
- VAE budget 12: ~1%, changes tiled output.
- QKV fusion microbench: 0.166 vs 0.169 s (1.3%, not worth architecture).
- Custom Metal kernels / rewritten attention / FFN: no profiling evidence; do
  not implement.

## Deployment

1. Keep default on `baseline`.
2. After human quality approval, enable BF16 only explicitly:
   `LTX2_COMPUTE_DTYPE=bfloat16` on the ComfyUI process and
   `render_profile="bf16"` in the job payload.
3. Do not set `MARY_LTX_DEFAULT_PROFILE=bf16` until approval.
4. Run one real approved shot through the Mary worker queue; the sequential test
   here used ComfyUI API, not the worker queue.

## Remaining potential

- Stage2 remains ~180 s BF16; no safe upstream flag or kernel change gave a
  verified further gain.
- Two-stage/TeaCache and custom sparse attention are quality-changing/untested;
  not recommended for SAFE.
- Three-job endurance and worker-queue execution remain untested.
