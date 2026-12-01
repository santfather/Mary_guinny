# WP-LTX-ACCEL-06 — RECOMMENDATIONS

## Result

**No additional acceleration beyond the established BF16 configuration was verified.**

- Clean BF16 direct 97f: **348.4 s** (stage 1 135.8 s, stage 2 175.8 s,
  VAE 34.6 s). This is the same BF16 configuration, not a new algorithm.
- The supplied ComfyUI BF16 baseline is **360.7 s** from COMPUTE-05.
- Target **340 s is NOT MET**; clean direct is 8.4 s above it.
- BF16 + VAE budget 12: **195.8 vs 196.4 s** at 49f (0.3%), output changed →
  reject.
- No transformer caching, selective precision, prefetch, or Stage-1 reuse was
  integrated.

## Keep

- BF16 opt-in profile from COMPUTE-05; default `baseline` unchanged.
- `low_ram=true`; SAFE distilled 8+3; no step reduction.

## Reject / defer

- **Asynchronous prefetch:** no measured GPU idle; MLX single command queue and
  `mx.load` mmap path; no PoC justified.
- **Selective BF16/FP32:** not implemented; all-BF16 is already the fastest
  verified path; no evidence a selective split beats it.
- **EasyCache / D2Cache / BWCache / ScalingCache:** PyTorch/CUDA or many-step
  video diffusion; 8+3 distilled schedule and quality constraints make them
  inapplicable without a quality experiment. External LTX study explicitly found
  residual reuse changes the clip.
- **Sparse/windowed attention:** external LTX study and our attention microbench
  bound the gain; quality-changing; reject.
- **Stage 1 reuse:** upstream supports it and it is valuable for preview→finish
  (external study: 18–20% less than two full renders), but it does **not** speed
  the first full render and would require a new artifact/API workflow. Defer.
- **VAE budget 12:** output-changing, no meaningful total gain.

## Next steps

1. Human-review BF16 visual quality before any production use.
2. If preview/final workflow is desired, prototype upstream `return_stage1` +
   `stage1=` without a new storage system.
3. Cleanly rerun ComfyUI BF16 97f if a production-grade number is required; the
   prior 360.7 s was not rerun after the stale-process discovery.
4. Do not pursue custom Metal kernels or caching for the 8+3 SAFE schedule
   without a new profiling result.
