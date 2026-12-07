# WP-LTX-PRODUCTION-08 — RECOMMENDATIONS

## Decision summary

- **No production code/default change is recommended in this WP.**
- Keep default `baseline`; do not automatically switch to `safe`/`bf16`.
- BF16 remains **EXPERIMENTAL/OPT-IN** until human A/B approval.
- Gemma peak is explained by the Gemma phase; no simultaneous Gemma+DiT was found.
- Prompt embedding cache is **not implemented**: upstream exposes no embeddings input;
  ComfyUI already caches exact repeated node executions; a private monkeypatch would
  save at most ~11.5 s per repeated prompt (~3%) with new state/invalidation risk.
- 448×832 preview is promising (**141.7 s vs 196.4 s**, 1.386×) but is **preview-only**:
  lower detail and +5.32 GB swap; not a final SAFE replacement.
- 480×854 snaps to **448×832**; do not silently upscale/crop to 576×1024 for final.

## SAFE default plan (not executed)

1. Start ComfyUI **without** `LTX2_COMPUTE_DTYPE` (FP32 internals).
2. Set `MARY_LTX_DEFAULT_PROFILE=safe` on the worker; no code change.
3. Keep explicit `render_profile` overrides; keep `baseline` available.
4. Test `resolve_profile(None) == safe`, explicit baseline, unknown fail-closed.
5. Roll back by removing the env.
6. A code default change (`get(..., "safe")`) would require updating
   `tests/test_render_profiles.py` and is **not applied**.

Do **not** run a BF16 server with `safe`/`baseline`: the server-level
`LTX2_COMPUTE_DTYPE=bfloat16` applies to every pipeline load. FP32 and BF16 jobs
cannot safely share one ComfyUI process.

## BF16 review

Use `runtime/benchmarks/wp_ltx_production_08/quality_ab/`:
- neutral A/B videos, side-by-side, contact sheet, instructions;
- mapping is separate (`AB_MAPPING.md`);
- PSNR 25.2228 dB / SSIM 0.872204;
- only **one** comparable shot pair exists; no three-shot set was fabricated.

## Rejected/deferred

- `mx.clear_cache()` extra calls: already in `aggressive_cleanup`; no change.
- Process isolation: no evidence; reload overhead; not implemented.
- Quantized Gemma: already `gemma-3-12b-it-4bit`.
- Prompt cache: not implemented; see above.
- Early rejection: Stage1 preview requires latent/Vae API not exposed by current
  node; deferred.
- 448×832 final: rejected; preview only.
- FPS interpolation: RIFE/MLX backend not installed/tested; deferred.
- Parallel GPU jobs / system Metal limit changes: prohibited.
