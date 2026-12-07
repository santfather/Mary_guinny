# WP-LTX-PRODUCTION-08 — MEMORY / PROMPT CACHE / RENDER EFFICIENCY / BF16 VALIDATION

> **Date:** 2026-12-01. **Branch:** `feature/wp-ltx-production-08` from
> `b91697d`. **Hardware:** M3 Pro, 18 GiB, macOS 27.2.1.
> **No production default change, migration, push or merge.**

## 1. Executive summary

This WP explains the memory lifecycle, prepares the BF16 human-review package, and
tests a lower-resolution preview. It does **not** switch production defaults and
does not claim a new transformer optimization.

Key results:

- **Gemma is not resident with DiT.** The pipeline loads Gemma, encodes, frees it,
  calls `aggressive_cleanup()` and only then loads DiT/VAE encoder/upsampler.
- **14.15 GB is a Gemma-phase sampled peak**, not a simultaneous Gemma+DiT total
  and not directly comparable to the later 11.71 GB overall peak.
- `mx.clear_cache()` is already used in `aggressive_cleanup()` after prompt and
  between stages; no extra clearing is warranted.
- **Prompt embedding cache was not implemented.** Upstream exposes no embeddings
  input for the distilled pipeline; ComfyUI already caches identical node
  executions; a private patch could save at most ~11.5 s per repeated prompt
  (~3%) and adds invalidation/state risk.
- **BF16 A/B package is prepared** for one comparable 97f shot. Only one matching
  pair exists; no three-shot comparison was fabricated.
- **448×832 preview**: **141.7 s** vs **196.4 s** at 576×1024, 49f BF16
  (**1.386×**), but lower detail and **+5.32 GB swap**; preview-only, not final.
- **SAFE** is already `distilled 8+3, low_ram=true, FP32 internals`; it is not a
  new algorithm. A deployment plan for making it default is prepared, **not
  executed**.
- **Target 340/350 s** is not reached by a quality-preserving full-resolution
  configuration in this WP.

## 2. Current baseline

| Configuration | Time | Stage 1 | Stage 2 | VAE | Metal peak | Status |
|---|---:|---:|---:|---:|---:|---|
| FP32 Direct SAFE 97f | 424.3 s | 162.7 | 223.0 | 36.2 | 11.71 GB | historical control |
| FP32 ComfyUI SAFE 97f | 425.7 s | 137.4 | 223.4 | 40.3 | 10.90 GB VAE | historical control |
| BF16 Direct SAFE 97f (COMPUTE-05) | 354.1 s | 136.3 | 180.1 | 35.4 | 11.71 GB | experimental |
| BF16 Direct clean SAFE 97f (ACCEL-06) | **348.4 s** | **135.8** | **175.8** | **34.6** | **11.71 GB** | clean control |
| BF16 ComfyUI SAFE 97f | 360.7 s | 116.6 | ~180 | 39.5 | 10.90 GB VAE | historical, not clean-rerun |

Same approved shot, prompt, start image, seed 42, cfg 3.0, 576×1024, 97f, 24 fps,
distilled 8+3, low_ram=true. The 360.7 s ComfyUI value is historical; the clean
348.4 s Direct value is not a substitute for a ComfyUI production measurement.

**Unit caveat:** reports label values “GB”; `ltx_core_mlx.utils.memory` divides by
1024³ (GiB), while the benchmark monitor may use 10⁹. Treat 14.15/11.71 as
reported source values, not as a single calibrated unit system. This does not
change the ordering, but prevents false precision.

## 3. Memory lifecycle

Actual code path (`ltx_pipelines_mlx/distilled.py`, `_base.py`):

1. `_stage1`: `_load_text_encoder()` loads Gemma 4-bit.
2. Positive prompt is encoded and materialized (`_encode_text`).
3. `self.prompt_encoder.free()`, then `aggressive_cleanup()` (gc + `mx.clear_cache()`).
4. `self.load()` loads DiT + VAE encoder + upsampler.
5. Stage 1 denoise at half resolution; cleanup.
6. VAE encoder/upsampler freed; Stage 2 denoise at full resolution; cleanup.
7. `_decode_and_save_video`: if `low_memory`, `self.dit = None`, `_loaded = False`,
   `aggressive_cleanup()`, then VAE/audio decoders load and decode.

Therefore:

- **Gemma and DiT are not simultaneously resident.**
- **DiT and VAE decoder are not simultaneously resident** under `low_memory`
  (the VAE *encoder* is needed for I2V conditioning and is loaded with DiT).
- `mx.clear_cache()` is already called at the phase boundaries where it matters.
- There is one Gemma load/encode/free per render, not one per stage.
- VAE auto-tiling remains active; streamed output remains active.

## 4. Gemma memory investigation

### 4.1. Why the 14.15 GB peak

The 14.15 GB figure came from the MEM-02 encode-phase sample. At that moment:

- Gemma 3 12B is loaded in **4-bit** (`mlx-community/gemma-3-12b-it-4bit`);
- its connector/feature extractor and prompt activations are live;
- MLX allocator cache may retain recently freed buffers;
- **DiT is not loaded yet** (freed prompt encoder happens before `self.load()`).

A 12B 4-bit text encoder is a multi-GB resident object; prompt activations plus
allocator cache can push the sampled encode peak above the later DiT/VAE phases.
This is not evidence of Gemma+DiT coexistence.

### 4.2. Is 14.15 comparable to 11.71?

No:

- 14.15 is an **encode-phase sample** from a different measurement context
  (MEM-02);
- 11.71 is the **overall Metal peak** from a later run;
- sampling intervals/methods differ (10 s vs 0.5 s vs 2 s);
- one is a transient phase high-water mark; the other is a pipeline-wide peak.

Do not add or subtract them. The correct statement is: “Gemma phase sampled
~14.15 GB; later overall peak 11.71 GB; they are different measurements.”

### 4.3. Can clearing help?

`aggressive_cleanup()` already calls `gc.collect()` and `mx.clear_cache()` after
prompt encoding, after stage 1, after stage 2, and before decode. Additional
`mx.clear_cache()` calls would only add synchronization/reallocation cost. No
change was made.

## 5. Prompt embedding cache

### 5.1. API facts

- `DistilledPipeline.generate_two_stage(prompt: str, ...)` takes text, not
  precomputed embeddings.
- `_stage1` calls `_load_text_encoder()`, then `_encode_text(encode_prompt)`;
  there is no `prompt_embeds`/`video_embeds` input.
- `_encode_prompts()` exists for CFG pipelines, but the distilled path uses
  `_encode_text` directly.
- ComfyUI's execution cache caches an entire node when all inputs match. It does
  not provide a prompt-only cache for different seeds.
- Prompt encoding in the controlled run: **11.5 s** (including Gemma load);
  the text conditioning itself is ~7.5 s.

### 5.2. Decision

**Not implemented.** To reuse embeddings for the distilled path one would have to
monkeypatch private `_stage1`/`_encode_text` lifecycle (skip Gemma load, inject
tensors), or add a new embeddings API upstream. A safe implementation would need:

- key: prompt, negative/NAG, Gemma model id/version, tokenizer/max length, dtype,
  pipeline/model version;
- no seed/start image in the key for text-only embeddings (they do not affect
  Gemma text encoding);
- in-memory LRU (8 entries) or existing storage; no pickle; bounded size;
- invalidation on model/dtype/pipeline version change;
- ComfyUI compatibility and numerical checks.

The ceiling is ~11.5 s per repeated prompt (~3.3% of 348.4 s), and exact repeats
already hit ComfyUI cache. The private-API patch, memory retention and
invalidation state are not justified by that ceiling for this iteration. This is
a **measured feasibility result**, not an assertion that caching is impossible.

## 6. Process isolation

- The existing single-process pipeline already frees Gemma before DiT and DiT
  before VAE.
- Separate prompt/DiT/VAE processes would require reloading Gemma (4 s+),
  serializing embeddings, Python startup, and a new orchestration path.
- No evidence of allocator leakage after `aggressive_cleanup()` was found.
- **Not implemented**; no new backend/queue/process architecture.

## 7. Quantized encoder feasibility

- Current Gemma: **`mlx-community/gemma-3-12b-it-4bit`**; already 4-bit.
- The encoder is loaded per render, not kept resident.
- No compatible Q8/Q4 alternative was downloaded or substituted.
- Changing encoder would be quality-changing; **no change**.

## 8. BF16 A/B quality validation

Package: `runtime/benchmarks/wp_ltx_production_08/quality_ab/`

| Artifact | Content |
|---|---|
| `A.mp4`, `B.mp4` | neutral labels; same shot/seed/prompt/size |
| `AB_side_by_side.mp4` | synchronized A/B |
| `AB_contact_first_mid_last.png` | first/middle/last |
| `frames/` | 0/24/48/72/96 |
| `AB_MAPPING.md` | separate mapping (do not open before scoring) |
| `REVIEW_INSTRUCTIONS.md` | review protocol |

Numerical (B FP32 reference vs A BF16):
**PSNR 25.2228 dB; SSIM 0.872204**; no NaN/Inf.

Only **one comparable shot pair** is available (same approved shot, same seed and
prompt). Two additional comparable pairs were not fabricated. BF16 remains
**EXPERIMENTAL**; human review is required.

## 9. SAFE profile/default analysis

Current code:

| Profile | Pipeline | Steps | low_ram | Compute dtype |
|---|---|---|---:|---|
| `baseline` | distilled | 8+3 | false | None (FP32 internals) |
| `safe` | distilled | 8+3 | **true** | None (FP32 internals) |
| `bf16` | distilled | 8+3 | true | bfloat16, env required |
| `fast` | distilled | 8+2 | true | None |

`safe` is **not a new algorithm**; it is `baseline` with block streaming. Default
selection is `MARY_LTX_DEFAULT_PROFILE` or `baseline`.

**Critical constraint:** `LTX2_COMPUTE_DTYPE` is process-level. If ComfyUI is
started with `bfloat16`, `safe` also runs BF16 internally. FP32 `safe` and BF16
jobs cannot share one ComfyUI process safely.

### Prepared default plan — not executed

1. Start ComfyUI **without** `LTX2_COMPUTE_DTYPE`.
2. Set `MARY_LTX_DEFAULT_PROFILE=safe` on the worker.
3. Keep explicit `render_profile` overrides; keep `baseline` available.
4. Verify `resolve_profile(None) == safe`; explicit baseline; unknown fail-closed.
5. Roll back by removing the env.

No code default change. A code change to `get(..., "safe")` would require updating
`tests/test_render_profiles.py`; it is intentionally not applied.

## 10. Early rejection

Actual BF16 stage costs: **135.8 s Stage 1**, **175.8 s Stage 2**, **34.6 s VAE**.
Stage 2 is not 43 s.

Possible early stops:

- **Start image:** dimensions/alpha/readability can be validated before queue;
  identity/expression defects require human or a proven classifier.
- **Prompt/conditioning:** static validation catches empty/invalid prompt and
  missing start image; not aesthetic quality.
- **After Stage 1:** upstream can return Stage-1 latents (`return_stage1=True`)
  and resume (`stage1=`), but the current custom node exposes neither a Stage-1
  preview nor a persisted latent. A preview would still need Stage 1 + a VAE
  decode at half resolution; no node/API exists.
- **After Stage 2 before VAE:** VAE is only 34.6 s; skipping it does not save the
  expensive 175.8 s refine.
- Automated visual rejection is not implemented; no classifier evidence.

**Decision:** standard preflight only; Stage-1 preview/final is deferred until a
proper latent/VAE preview path exists.

## 11. Resolution experiment

`480×854` is not valid for a two-stage pipeline; `snap_output_dimensions` floors
to **448×832** (multiples of 64). No hidden crop was applied.

Measured 49f BF16 preview:

| Configuration | Time | Stage 1 | Stage 2 | VAE | Metal peak | Swap delta | Quality |
|---|---:|---:|---:|---:|---:|---:|---|
| 576×1024 BF16 49f | 196.4 s | 86.2 | 89.7 | 19.1 | 9.26 GB | −0.95 GB | control |
| **448×832 BF16 49f** | **141.7 s** | 70.6 | 58.2 | 11.7 | 8.72 GB | **+5.32 GB** | preview-only, lower detail |

Speedup **1.386×** at 49f; no 97f run. The lower resolution loses fur/detail;
upscaling to 576×1024 would require explicit pad/crop and is **not final SAFE**.
It is a possible preview profile only, subject to a separate quality gate.

## 12. FPS interpolation

- RIFE has no installed Apple-Silicon/MLX backend in this environment.
- No dependency was installed; no CUDA path was attempted.
- `ffmpeg minterpolate` exists but is non-neural and was not benchmarked; it is
  not a safe assumption for face/fur quality.
- **FPS interpolation not implemented/not tested**; keep native 24 fps for SAFE.

## 13. Queue efficiency

Observed serial behavior:

- ComfyUI 97f job then 49f job: **425.7 s**, then **230.7 s**; no slowdown or
  memory accumulation in available counters.
- `execution_cached` nodes 1/2 on the second job.
- No parallel GPU jobs; no queue architecture change.

Unmeasured:

- pipeline/model reconstruction per job;
- browser memory;
- global inter-job overhead across production runs;
- 3-job endurance and real worker-queue path.

**No queue code changed.**

## 14. Production acceptance metrics

Data from the read-only production/audit snapshot:

- 22 approved attempts / 167 attempts = **13.2%** raw approval ratio.
- 167 / 22 = **7.59 attempts per approved attempt** (not per approved shot).
- 24-shot series sample: 7 h 05 min ≈ **2.20 minutes per generated second**
  (425 min / 192.96 s); this is **generated**, not accepted, and one series only.
- Global **minutes per accepted second** is **NOT COMPUTABLE**: render minutes
  per accepted attempt and exclusion of test/benchmark attempts are not present
  in the confirmed data.
- The 22/167 ratio includes all recorded attempts and must not be presented as a
  production acceptance rate without filtering tests/benchmarks.

## 15. Benchmarks

| Backend | Configuration | Time | Speedup | Peak Metal | Swap | Quality | Status |
|---|---|---:|---:|---:|---|---|---|
| Direct | FP32 SAFE 97f | 424.3 s | 1.00× | 11.71 GB | −0.85 GB | PASS | historical |
| Direct | BF16 SAFE 97f clean | 348.4 s | 1.218× vs FP32 | 11.71 GB | +0.40 GB | PASS visual/HUMAN | control |
| ComfyUI | BF16 SAFE 97f | 360.7 s | 1.180× vs FP32 | 10.90 VAE | peak 8.09 GB | PASS visual/HUMAN | historical |
| Direct | BF16 448×832 49f | 141.7 s | 1.386× vs 576×1024 49f | 8.72 GB | +5.32 GB | preview only | PRELIMINARY |
| Direct | BF16 576×1024 49f | 196.4 s | 1.00× | 9.26 GB | −0.95 GB | PASS visual | control |
| Direct | FP16 97f | 577.7 s | 0.603× | 11.71 GB | +4.48 GB | NOT REVIEWED | REJECTED |
| Direct | FAST 8+2 97f | 330.2 s | 1.055× | 11.71 GB | −0.53 GB | **FAIL** | REJECTED |

Q4/attention microbench (COMPUTE-05): Stage-2 per block QKV 0.1685 s,
FFN 0.4934 s, attention 0.2904 s.

## 16. Quality

- BF16 A/B: PSNR 25.2228 dB, SSIM 0.872204; contact visually coherent.
- **PASS visual / HUMAN REVIEW REQUIRED**; BF16 is not production-approved.
- 448×832 preview retains identity but loses detail; **not final**.
- No new 97f BF16/FP32 pair was generated; one comparable pair.
- No subjective conclusion is made on behalf of the user.

## 17. Code changes

**No production code changes in this WP.** No new cache, service, scheduler,
queue, migration or dependency.

New artifacts:
- `docs/REPORTS/WP_LTX_PRODUCTION_08_REPORT.md`
- `docs/REPORTS/WP_LTX_PRODUCTION_08_BENCHMARKS.csv`
- `docs/REPORTS/WP_LTX_PRODUCTION_08_RECOMMENDATIONS.md`
- `runtime/benchmarks/wp_ltx_production_08/quality_ab/`
- `runtime/benchmarks/wp_ltx_production_08/preview_448x832/`
- logs under `runtime/logs/benchmarks/wp_ltx_production_08/`

The existing `safe`/`bf16` profiles are unchanged. `PROJECT_TECHNICAL_HISTORY` and
`PROJECT_STATUS_SUMMARY` are updated with this WP after measurements; history is
not rewritten.

## 18. Tests

No production code changed, so the regression suite was not rerun in this WP.
Last confirmed at COMPUTE-05 checkpoint:

| Suite | Result |
|---|---|
| Backend | **416 passed** |
| Root | **138 passed** |
| UI unit | **14 passed** |
| Browser E2E | **2 passed** |
| Build / `make verify` | **PASS** |
| ComfyUI BF16 render | PASS |

New targeted checks in this WP: A/B asset dimensions (576×1024, 97f, 24 fps),
PSNR/SSIM calculation, preview 448×832 validity, read-only metrics arithmetic.
No worker-queue E2E or GPU BF16/FP32 pair was run.

## 19. Production readiness

| Target | Decision |
|---|---|
| SAFE profile analysis | **prepared; no default switch** |
| BF16 | **NO-GO until human A/B approval** |
| Prompt cache | **NOT IMPLEMENTED; ceiling ~3%** |
| Process isolation | **NOT IMPLEMENTED; no evidence** |
| Early rejection | **DEFERRED**; no Stage-1 preview API |
| 448×832 final | **REJECTED**; preview only |
| FPS interpolation | **NOT TESTED/DEFERRED** |
| Production default `safe` | **prepared as env plan; not applied** |
| 340/350 s target | **NOT MET** |

## 20. Next steps

1. Human A/B review of BF16 using the neutral package; record preference before
   opening the mapping.
2. Clean ComfyUI BF16 97f paired run if a production Comfy number is needed.
3. If SAFE default is approved, deploy via `MARY_LTX_DEFAULT_PROFILE=safe`, with
   ComfyUI **unset** `LTX2_COMPUTE_DTYPE`; do not mix FP32/BF16 in one process.
4. If preview is pursued, add a proper Stage-1 latent/preview path, not a hidden
   crop; 448×832 can be a preview only.
5. Do not implement prompt cache without an upstream embeddings API; the measured
   ceiling is ~11.5 s per repeated prompt.
6. Measure queue overhead/three-job endurance separately in a worker acceptance.
