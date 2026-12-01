# WP-LTX-MEM-02 — RECOMMENDATIONS

## Decision

**No new production profile is recommended from this package.** The measured
quality-preserving SAFE path remains **411.8 s** (direct MLX); the production
ComfyUI path is **602.4 s**. The target **<350 s without quality loss is NOT MET**.

- Keep SAFE as the explicit candidate: distilled **8+3**, `low_ram=true`.
- Keep FAST 8+2 experimental: 330.2 s but **last-frame facial distortion**.
- Keep FP16 off: 577.7 s and +4.48 GB swap in this MLX build.
- Do not use 6+3/5+x: no quality-preserving speed evidence; current-pressure runs
  were slower (394–401 s at 49f) and not target-valid.
- Default remains `baseline` unless deployment explicitly sets
  `MARY_LTX_DEFAULT_PROFILE=safe`; unknown values fail closed.

## Runtime reproducibility

Use `python scripts/apply_ltx_runtime_patch.py --dry-run|--check|--rollback`.
The patch is pinned to custom-node commit `d38b63ab…`, is idempotent, and checks
the workflow fields. Do not deploy the new workflow without this runtime patch.

## Memory findings

The upstream pipeline already frees Gemma before transformer load and frees the
DiT before VAE decode; no duplicate cleanup was added. `low_ram=true` avoids the
low_ram=false swap blow-up, but Metal peaks remain ~11.7 GB and encode phase
sampled ~14.2–14.6 GB. A separate prompt-encoder process would move, not lower,
the peak; it is not justified without a measured memory win.

## Next controlled step

1. Deploy SAFE only as explicit profile / `MARY_LTX_DEFAULT_PROFILE=safe` after
   human quality approval.
2. Run a native-MLX worker prototype against the same shot (direct 411.8 s vs
   ComfyUI 602.4 s suggests server overhead is material); this is a separate
   architecture decision.
3. Re-run the 97f SAFE benchmark after macOS memory pressure is reset; the
   current sequential runs show strong system-state variance.
4. Test two sequential jobs and two-stage/TeaCache only after memory pressure is
   controlled; both are **NOT TESTED** here.
