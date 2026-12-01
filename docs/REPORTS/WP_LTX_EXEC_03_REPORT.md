# WP-LTX-EXEC-03 — CONTROLLED LTX EXECUTION REPORT

> **Date:** 2026-11-09. **Branch:** `feature/wp-ltx-exec-03` (from MEM-02 `4c8beb3`).
> **Hardware:** MacBook Pro M3 Pro, 18 GiB unified memory, macOS 27.2.1.
> **No production migration, series run, dependency update, native-backend switch,
> push or merge.**

## A. Summary

- The **direct MLX vs ComfyUI slowdown was not a 190 s ComfyUI overhead**.
- Controlled 49f: **ComfyUI 231.3 s vs direct 238.0 s**.
- Controlled 97f: **ComfyUI 425.7 s vs direct 424.3 s**.
- The historical **602.4 s** ComfyUI result occurred under severe memory pressure
  (1.23 GB minimum available, 10.74 GB swap peak); it is **historical and not
  comparable** to the controlled pair.
- A second sequential ComfyUI SAFE 49f job completed in **230.7 s**, essentially
  identical to the first 49f job (**231.3 s**), with lower swap peak.
- **Native MLX integration is not justified**: no reproducible execution
  advantage remained after controlled pairing. No second backend was added.
- **Target <350 s without quality loss remains NOT MET.** FAST 8+2 reaches
 330.2 s only with a facial-quality failure.
- Production default stays `baseline`; SAFE is the only quality-preserving
  candidate.

## B. Root cause

The earlier direct/ComfyUI gap was dominated by **system memory state**, not the
ComfyUI execution graph:

- Controlled 97f direct: 424.3 s; ComfyUI: 425.7 s → **0.997×**, effectively equal.
- Controlled 49f direct: 238.0 s; ComfyUI: 231.3 s → **0.97×**, ComfyUI slightly
  faster in this pair.
- The historical 602.4 s run had minimum available **1.23 GB** and swap peak
  **10.74 GB**. The controlled 97f pair had minimum available **2.07 GB** and
  swap peak **7.29 GB**.
- ComfyUI idle RSS is only ~**0.6 GB**; it cannot explain a 190 s gap.
- Both backends use the same q4 weights, Gemma, VAE, distilled 8+3, low_ram=true,
  cfg 3.0, seed 42 and 576×1024/97f.
- Second ComfyUI job reused execution-cached nodes 1/2 (`LTX2MLXModelLoader` /
  `LoadImage`) and did not degrade.

Stage comparison (97f):

| Stage | Direct MLX | ComfyUI |
|---|---:|---:|
| Gemma load | part of encode | 4.0 s |
| Prompt encode | 12.1 s | 11.5 s |
| Stage 1 (8 steps) | 162.7 s | 137.4 s |
| Stage 2 (3 steps) | 223.0 s | 223.4 s |
| VAE decode | 36.2 s | 40.3 s |
| Wall total | **424.3 s** | **425.7 s** |

No extra full model reload or prompt-encoding pass was observed in the ComfyUI
path.

## C. Code changes

**No production code change was retained in EXEC-03.** The controlled result did
not prove a ComfyUI defect or a native advantage, so adding a backend/patch would
violate YAGNI/KISS. The existing runtime patch from MEM-02 remains reproducible.

Runtime-only benchmark harness adjustment (not part of Git):
`run_bench.py --monitor-interval` allows lower-frequency Metal sampling for timing
runs; it is test instrumentation, not production code.

New report files:
- `docs/REPORTS/WP_LTX_EXEC_03_REPORT.md`
- `docs/REPORTS/WP_LTX_EXEC_03_BENCHMARKS.csv`
- `docs/REPORTS/WP_LTX_EXEC_03_RECOMMENDATIONS.md`

No new classes, dependencies, endpoints, queues, schedulers or services.

## D. Benchmarks

Normalized input:

- shot `2cd6feb3-f596-41f9-8470-2abb5e944ff0`
- start artifact `3f0d2a9b…`
- SHA256 `e63b10ee…` (verified)
- 576×1024, 97f, 24 fps, seed 42, cfg 3.0, distilled 8+3, low_ram=true
- prompt version 3, prompt SHA `5762774f…`

| Backend | Configuration | Time | Speedup | Peak Metal | Swap I/O | Quality | Status |
|---|---|---:|---:|---:|---|---|---|
| direct | historical SAFE 8+3 97f | 411.8 s | 0.97× vs new direct | 11.71 GB | −0.25 GB used | PASS visual | HISTORICAL |
| ComfyUI | historical SAFE 8+3 97f | 602.4 s | 0.70× | 10.90 GB VAE | min 1.23; peak 10.74 GB | PASS visual | HISTORICAL, pressure |
| direct | new SAFE 8+3 97f | **424.3 s** | **1.00×** | 11.71 GB | 4.24→3.39 GB | PASS visual | PASS |
| ComfyUI | new SAFE 8+3 97f | **425.7 s** | **1.00×** | 10.90 GB VAE | min 2.07; peak 7.29 GB | PASS visual | PASS |
| direct | SAFE 8+3 49f | 238.0 s | N/A (49f) | 9.26 GB | +0.68 GB | PASS visual | PASS |
| ComfyUI | SAFE 8+3 49f first | 231.3 s | N/A (49f) | 8.63 GB VAE | min 2.67; peak 7.24 GB | PASS visual | PASS |
| ComfyUI | SAFE 8+3 49f second, after 97f | 230.7 s | N/A (49f) | 8.63 GB VAE | min 3.08; peak 6.17 GB | PASS visual | PASS |
| direct | FAST 8+2 97f (historical) | 330.2 s | 1.28× | 11.71 GB | −0.53 GB | **FAIL last frame** | REJECTED |
| direct | FP16 97f (historical) | 577.7 s | 0.73× | 11.71 GB | +4.48 GB | NOT REVIEWED | REJECTED |
| direct | original low_ram=false | BLOCKED | N/A | NOT MEASURED | 0.57→10.44 GB | NOT REVIEWED | BLOCKED |

Actual swap I/O counters (swap-in/swap-out bytes) were **NOT AVAILABLE** from the
available tools; `swap used` and swap peak are reported separately and are not
I/O bytes.

## E. Memory

- Controlled new direct 97f: Metal peak **11.71 GB**; sampled RSS 2.08 GB at 10 s
  interval (under-samples short peaks; earlier 0.5 s run measured 4.45 GB, so do
  not treat 2.08 as an improvement).
- Controlled ComfyUI 97f: minimum available **2.07 GB**; swap peak **7.29 GB**.
- Sequential ComfyUI second job: minimum available **3.08 GB**; swap peak
  **6.17 GB** (better than first 49f's 7.24 GB).
- Historical high-pressure ComfyUI: minimum available 1.23 GB, swap peak 10.74 GB.
- Units are decimal GB (10^9 bytes), not GiB.
- The **14.15 GB encode peak** and **11.71 GB overall peak** come from different
  sampling/methods and phases: encode phase peak is a sampled active-Metal high
  water mark; the reported overall peak is `mx.get_peak_memory` after pipeline
  cleanup. They must not be combined as one metric.
- Gemma is already freed before DiT load; DiT is already freed before VAE decode;
  VAE tiling is automatic. No duplicate cleanup was added.

## F. Native MLX

- Direct native path was measured as the experimental harness.
- Controlled 97f: direct 424.3 s vs ComfyUI 425.7 s; no reproducible advantage.
- No native worker/integration was implemented. ComfyUI remains the production
  executor; native remains a research option only.
- Adding a second backend would duplicate worker/API/storage logic without a
  measured benefit.

## G. Sequential jobs

ComfyUI sequence: 97f job → 49f job on the same server.

- Job 1: **425.7 s**, min available 2.07 GB, swap peak 7.29 GB.
- Job 2: **230.7 s**, min available 3.08 GB, swap peak 6.17 GB, execution-cached
  nodes 1/2.
- No measurable slowdown or memory accumulation in the available counters.
- Only **two** sequential jobs were run; three-job endurance and a real Mary worker
  queue run are **NOT TESTED**.
- No parallel GPU jobs, no lease/heartbeat regression observed.

## H. Quality

Contact sheet: `runtime/benchmarks/wp_ltx_exec_03/contact-safe-direct-comfy.png`

- Direct SAFE 97f and ComfyUI SAFE 97f: matching composition, cat identity, eyes,
  fur, stable background; first/middle/last frames coherent.
- Quality status: **PASS visual / HUMAN REVIEW REQUIRED**.
- FAST 8+2 remains **FAIL** from the historical result; no new FAST promotion.
- No human approval was obtained.

## I. Tests

| Suite | Result |
|---|---|
| Backend | **415 passed** |
| Root | **138 passed** |
| UI unit | **14 passed** |
| Browser E2E Stage 5 + 6F | **2 passed** |
| UI build / TypeScript | **PASS**, 416.67 kB |
| `make verify` | **PASS** |
| ComfyUI startup / object_info | PASS |
| Real ComfyUI API render | PASS |
| Runtime patch idempotency | PASS (from MEM-02) |
| Sequential jobs | 2 PASS |
| Worker queue end-to-end | **NOT TESTED** |

`alembic check` production still reports the pre-existing 0012 migration as
unapplied; EXEC-03 adds no migration.

## J. Production readiness

| Target | Decision |
|---|---|
| SAFE 8+3 ComfyUI controlled execution | **GO for controlled validation** |
| Historical 602 s claim | **INVALID as backend overhead** |
| Native MLX production integration | **NO-GO — no measured gain** |
| Target <350 s | **NO-GO — NOT MET** |
| FAST 8+2 | **NO-GO — quality failure** |
| FP16 | **NO-GO — regression** |
| Automatic production default switch | **NO-GO** |
| Three-job endurance / real worker queue | **NOT TESTED** |

## K. Remaining risks

- Controlled results are sensitive to background apps, page cache and swap; the
  same binary produced 425.7 s controlled and 602.4 s under pressure.
- The encode phase can reach ~14.2 GB Metal, above the recommended 13.3 GiB.
- Only two sequential ComfyUI API jobs were measured; a real worker/queue
  sequential test is still needed.
- No human visual approval; SAFE remains a candidate, not production-approved.
- Native MLX was not integrated; no second backend exists.
- Worker timeout/cancellation under a native-like direct path remains untested;
  the existing ComfyUI queue/lease path was not exercised by this benchmark.

## L. Artifacts

- [Benchmarks CSV](WP_LTX_EXEC_03_BENCHMARKS.csv)
- [Recommendations](WP_LTX_EXEC_03_RECOMMENDATIONS.md)
- Manifest: `runtime/benchmarks/wp_ltx_exec_03/manifest.json`
- Logs: `runtime/logs/benchmarks/wp_ltx_exec_03/`
- Videos: `runtime/benchmarks/wp_ltx_exec_03/videos/`
- Contact: `runtime/benchmarks/wp_ltx_exec_03/contact-safe-direct-comfy.png`

## Complexity control

| Metric | Count |
|---|---:|
| Modified production files | **0** |
| New files | **3** (required reports only) |
| Deleted files | **0** |
| New dependencies | **0** |
| New classes | **0** |
| New functions | **0** production; benchmark harness option only outside Git |

Reuse: existing direct MLX pipeline harness, ComfyUI custom node/workflow, worker
profiles/metrics/runtime patch, and the existing queue/storage/API. No new backend,
scheduler, queue, storage or monitoring framework.

## Final required numbers

- Historical direct SAFE: **411.8 s** (old measurement, not new).
- Historical ComfyUI SAFE: **602.4 s** (memory-pressure historical, not overhead).
- New direct SAFE 97f: **424.3 s**.
- New ComfyUI SAFE 97f: **425.7 s**.
- New optimized production-path: **425.7 s**; target <350 **NOT MET**.
- Actual direct-vs-ComfyUI speedup: **0.997×** (effectively equal).
- Peak Metal: **11.71 GB** direct; VAE **10.90 GB** ComfyUI; encode sampled ~14.15 GB.
- Peak RSS: **4.45 GB** earlier 0.5 s sample; **2.08 GB** at 10 s is under-sampled.
- Swap: direct 97f 4.24→3.39 GB; ComfyUI min available 2.07 GB, peak 7.29 GB;
  sequential second min 3.08 GB, peak 6.17 GB.
- Quality: **PASS visual / HUMAN REVIEW REQUIRED**; FAST **FAIL**.
- Production readiness: **NO-GO for target/native/FAST; GO for SAFE controlled validation only**.
