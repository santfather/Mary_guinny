# WP-LTX-UPSTREAM-04 — VERIFIED UPSTREAM OPTIMIZATIONS REPORT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-upstream-04` from EXEC-03
> `a0119f9`. **Hardware:** M3 Pro, 18 GiB, macOS 27.2.1.
> **No production code changes, migrations, model deletion, series run, push or merge.**

## A. Summary

**No tested upstream knob produced a quality-preserving, reproducible speedup.**
The best verified configuration remains **SAFE distilled 8+3, low_ram=true**
(ComfyUI controlled 97f **425.7 s**; direct native **424.3 s**).

Key screens on the 49f representative clip:

| Variant | Time | vs baseline | Output SHA | Decision |
|---|---:|---:|---|---|
| baseline, `DIT_EVAL_EVERY=8` | 223.6 s | 1.000× | reference | keep |
| `DIT_EVAL_EVERY=16` | 223.5 s | 1.000× | identical | no help |
| AdaLN dedupe/lazy off | 223.4 s | 1.001× | identical | no help |
| VAE keep-cache on | 224.3 s | 0.997× | identical | no help |
| VAE budget 12 GB | 221.3 s | 1.011× | **different** | not adopted |
| SOL-TAU | 217.7 s | 1.027× | identical | no actual effect |
| FP16 (historical) | 577.7 s | — | — | rejected |
| FAST 8+2 (historical) | 330.2 s | — | quality fail | rejected |

The 1.011× VAE-budget result is within run-to-run noise, changes tiled decode
output, and raises peak Metal (10.05 GB vs 9.26 GB). It is not worth a new flag.

**Target <350 s: NOT MET.** The only sub-350 result (FAST 330.2 s) fails quality.

## B. Root cause / stage profile

Installed `ltx-pipelines-mlx`/`ltx-core-mlx` is **0.18.0** at upstream commit
`f14dbf93…`; current upstream docs describe the same core flags. Verified:

- `LTX2_DIT_EVAL_EVERY` default **8**; 16 produced no gain and identical output.
  Staying at 8 preserves watchdog margin.
- AdaLN dedupe and lazy gather are **already enabled** (`1/1`); disabling them
  gave no gain.
- Block streaming uses `mx.compile(shared_block, inputs=shared_block)` and
  per-block `mx.eval` with `mx.set_cache_limit(0)`; this is already active under
  `low_ram=true`.
- VAE decode auto-tiling is active; `KEEP_CACHE` had no effect.
- Zero-copy/streamed frame/audio writes are already used; no re-encode was found.
- 49f stage timings: encode 11.4 s, stage1 97.3 s, stage2 105.9 s, VAE 19.0 s.
  Stage2 is ~47% of wall time; its three refine forwards remain the dominant cost.
- Per-block/attention/FF sub-block timings were **NOT MEASURED**; adding invasive
  instrumentation was not justified because no upstream switch changed the stage
  cost materially.

Controlled 97f remains: direct **424.3 s** vs ComfyUI **425.7 s** (0.997×). The
historical 602.4 s is memory-pressure behavior, not ComfyUI overhead.

## C. Code changes

**No production code change was retained.** No upstream flag gave a verified
gain that justified adding configuration or runtime code.

New files are reports only:
- `docs/REPORTS/WP_LTX_UPSTREAM_04_REPORT.md`
- `docs/REPORTS/WP_LTX_UPSTREAM_04_BENCHMARKS.csv`
- `docs/REPORTS/WP_LTX_UPSTREAM_04_RECOMMENDATIONS.md`

The existing runtime patch remains unchanged and reproducible.

## D. Upstream optimization classification

### 1. Already implemented upstream and active

- AdaLN dedupe + lazy gather (`LTX2_ADALN_DEDUPE=1`, `LAZY=1`).
- `LTX2_DIT_EVAL_EVERY=8` per-block sync.
- `LTX2_GEMMA_EVAL_EVERY=1` per-layer sync.
- `--low-ram`: `mx.compile` streaming block, cache limit 0, per-block sync,
  mmap weight eviction.
- `mx.compile` for RoPE and streaming block forward.
- VAE auto-tiling (`LTX2_VAE_DECODE_BUDGET_GB`, default half unified memory).
- Streamed VAE/audio output through ffmpeg; no extra encode.
- Gemma freed before DiT; DiT freed before VAE.

### 2. Implemented upstream, disabled by default

- `LTX2_VAE_DECODE_KEEP_CACHE` (off; tested, no help).
- `LTX2_SOL_TAU` (off; tested, byte-identical/no effect at this scope).
- `LTX2_COMPUTE_DTYPE=float16` (off; historical regression).
- `LTX2_GEMMA_MAX_LENGTH` lowering (off; quality risk, not tested).
- TeaCache (off; not applicable to distilled; not tested).
- `LTX2_DIT_EVAL_EVERY=0` (unsafe watchdog path; not tested).

### 3. Tested and faster

- **None retained.** VAE budget 12 GB is ~1% but output changed and peak rose;
  not a confirmed win.

### 4. Tested and no help

- `LTX2_DIT_EVAL_EVERY=16` (identical time/output; keep 8).
- AdaLN dedupe/lazy off (identical time/output; keep defaults).
- VAE keep-cache (identical output/time; higher RSS).
- SOL-TAU (byte-identical output and no stage gain at 49f).
- VAE budget 12 GB (within noise, output changed).

### 5. Not applicable / not safe on M3 Pro 18 GiB

- Two-stage/TeaCache full 97f: memory risk; not tested.
- FP16: slower and +4.48 GB swap in MEM-02; rejected.
- Higher VAE budgets may raise peak; not pursued.
- `LTX2_DIT_EVAL_EVERY=0` unsafe watchdog path; not tested.

### 6. Not tested for objective reasons

- Full 97f for every micro-variant: ruled out because 49f showed no material stage
  gain; avoided waste.
- TeaCache/sol at 97f: output-changing or no effect at 49f; no quality approval.
- Three sequential jobs and real Mary worker queue: only two ComfyUI API jobs
  were practical; worker/queue endurance remains NOT TESTED.
- Native MLX: already rejected in EXEC-03 under controlled equal measurements.

## E. Benchmarks

Approved shot `2cd6feb3…`, image SHA `e63b10ee…`, 576×1024, 97f, 24 fps, seed 42,
distilled 8+3, low_ram=true. 49f screens use the same prompt/seed.

| Backend | Configuration | Time | Speedup | Peak Metal | Swap | Quality | Status |
|---|---|---:|---:|---:|---|---|---|
| direct | baseline 49f 8+3 | 223.6 s | 1.000× | 9.26 GB | +1.20 GB | PASS | PASS |
| direct | DIT eval 16 49f | 223.5 s | 1.000× | 9.26 GB | +0.22 GB | PASS | NO HELP |
| direct | AdaLN off 49f | 223.4 s | 1.001× | 9.26 GB | +0.66 GB | PASS | NO HELP |
| direct | VAE cache 49f | 224.3 s | 0.997× | 9.26 GB | −0.13 GB | PASS | NO HELP |
| direct | VAE budget 12 49f | 221.3 s | 1.011× | 10.05 GB | +0.04 GB | output changed | NOT ADOPTED |
| direct | SOL-TAU 49f | 217.7 s | 1.027× | 9.26 GB | +0.58 GB | byte-identical | NO EFFECT |
| direct | SAFE 97f | 424.3 s | 1.00× | 11.71 GB | −0.85 GB | PASS | NEW |
| ComfyUI | SAFE 97f | 425.7 s | 1.00× | 10.90 GB VAE | min 2.07; peak 7.29 GB | PASS | NEW |
| ComfyUI | sequential 49f #2 | 230.7 s | N/A | 8.63 GB VAE | min 3.08; peak 6.17 GB | PASS | STABLE |
| direct | historical SAFE 97f | 411.8 s | historical | 11.71 GB | −0.25 GB | PASS | HISTORICAL |
| ComfyUI | historical SAFE 97f | 602.4 s | historical | 10.90 GB VAE | min 1.23; peak 10.74 GB | PASS | HISTORICAL |
| direct | FAST 8+2 | 330.2 s | historical | 11.71 GB | −0.53 GB | FAIL | REJECTED |
| direct | FP16 | 577.7 s | historical | 11.71 GB | +4.48 GB | NOT REVIEWED | REJECTED |

Full CSV: `WP_LTX_UPSTREAM_04_BENCHMARKS.csv`.

## F. Memory

- Baseline 49f: Metal **9.26 GB**; RSS **2.08 GB** at 2 s sampling; swap +1.20 GB.
- DIT16: same Metal/RSS, swap +0.22 GB; output identical.
- ADALN off: same Metal; no gain.
- VAE keep-cache: same output/time; RSS 4.52 GB vs 2.08 GB in this run.
- VAE budget 12: Metal **10.05 GB**; output changed; 1% time.
- 97f direct: Metal **11.71 GB**; encode sample ~14.15 GB; VAE 36.2 s.
- 97f ComfyUI: VAE Metal **10.90 GB**, min available **2.07 GB**, swap peak **7.29 GB**.
- Sequential second 49f: min available **3.08 GB**, swap peak **6.17 GB**; no
  accumulation in available counters.
- Units: decimal GB. Swap I/O byte counters: **NOT AVAILABLE**; swap used/peak are
  not I/O.

## G. Sequential jobs

Two ComfyUI SAFE jobs, 97f then 49f on the same server:

- 97f: **425.7 s**, min 2.07 GB, swap peak 7.29 GB.
- 49f: **230.7 s**, min 3.08 GB, swap peak 6.17 GB; execution-cached nodes 1/2.
- No slowdown, no observed memory growth, no hung process.
- Three-job and real worker-queue tests: **NOT TESTED**.

## H. Quality

- Baseline/DIT16/ADALN/VAE-cache/SOL outputs were **byte-identical** (same SHA).
- VAE budget12 output **differed** (tiled decode change); not reviewed/approved.
- SAFE 97 direct/ComfyUI contact sheet remains visually coherent:
  `runtime/benchmarks/wp_ltx_exec_03/contact-safe-direct-comfy.png`.
- **PASS visual / HUMAN REVIEW REQUIRED**; no production approval.
- FAST 8+2 remains **FAIL** from prior history.

## I. Tests

| Suite | Result |
|---|---|
| Backend | **415 passed** |
| Root | **138 passed** |
| UI unit | **14 passed** |
| Browser E2E Stage 5 + 6F | **2 passed** |
| UI build / TypeScript | **PASS** |
| `make verify` | **PASS** |
| ComfyUI startup / object_info | PASS |
| Runtime patch | PASS / unchanged |
| Real GPU renders | PASS |
| New production code tests | none (no production code changed) |

`alembic check` production still reports pre-existing 0012 as unapplied; no new
migration.

## J. Production readiness

| Target | Decision |
|---|---|
| SAFE 8+3 baseline | **GO for controlled validation only** |
| Upstream flag optimization | **NO-GO — no verified gain** |
| Target <350 s | **NO-GO — NOT MET** |
| FAST 8+2 | **NO-GO — quality failure** |
| FP16 | **NO-GO — regression** |
| Native MLX | **NO-GO — controlled parity** |
| Automatic default switch | **NO-GO** |
| Three-job/worker-queue | **NOT TESTED** |

## K. Remaining risks

- Stage2 remains the dominant cost (3 forwards ≈224 s at 97f); no safe upstream
  flag reduced it measurably.
- Performance is sensitive to system memory/swap; historical 602 s vs controlled
  425.7 s is the same binary under different pressure.
- VAE budget changes output; no human review.
- TeaCache/two-stage, FP16 quality, three-job and worker-queue behavior remain
  not tested.
- No production changes were made; rollback is trivial because no code was added.

## L. Artifacts

- [Benchmarks CSV](WP_LTX_UPSTREAM_04_BENCHMARKS.csv)
- [Recommendations](WP_LTX_UPSTREAM_04_RECOMMENDATIONS.md)
- Logs: `runtime/logs/benchmarks/wp_ltx_upstream_04/`
- Videos: `runtime/benchmarks/wp_ltx_upstream_04/videos/`
- EXEC-03 controlled artifacts: `runtime/benchmarks/wp_ltx_exec_03/`

## Complexity control

| Metric | Count |
|---|---:|
| Modified production files | **0** |
| New files | **3** (required reports) |
| Deleted files | **0** |
| New dependencies | **0** |
| New classes | **0** |
| New functions | **0** production |

Reused all existing pipelines, worker, profiles, metrics, ComfyUI node/workflow,
runtime patch and benchmark harness. No new backend, scheduler, queue, storage or
monitoring framework.

## Final numbers

- Historical direct SAFE: **411.8 s**.
- Historical ComfyUI SAFE: **602.4 s** (memory-pressure historical).
- New direct SAFE 97f: **424.3 s**.
- New ComfyUI SAFE 97f: **425.7 s**.
- New optimized production path: **425.7 s**.
- Speedup: **0.997×** direct/ComfyUI, effectively equal; **target <350 s NOT MET**.
- Peak Metal: **11.71 GB** direct; **10.90 GB VAE** ComfyUI; encode sample ~14.15 GB.
- Peak RSS: **4.45 GB** earlier 0.5 s sample; 2.08 GB at 2–10 s under-sampled.
- Swap: direct −0.85 GB used; ComfyUI min 2.07 GB / peak 7.29 GB; sequential second
  min 3.08 GB / peak 6.17 GB.
- Quality: **PASS visual / HUMAN REVIEW REQUIRED**; FAST **FAIL**.
- Production readiness: **NO-GO for target/FAST/FP16/native; SAFE controlled only**.
