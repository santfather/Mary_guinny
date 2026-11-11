# WP-MARY-STUDIO-PERFORMANCE-08 — STAGE 4D REPORT

> **Date:** 2026-11-09, 19:10–19:55 Europe/Warsaw.
> **Branch:** `fix/wp-stabilize-02-test-isolation`.
> **Baseline HEAD:** `36923705f579a575cd6209dd47dcf0b7708eace3` + uncommitted Stage 4A–4C.
> **Scope:** measure, optimize confirmed CPU/DB costs, rerun full regression.
> **No commits, push, merge, GPU, ComfyUI, MLX, migrations or production writes.**

## 1. Git baseline and changed files

Baseline tests: **400 backend / 124 root / 14 UI**, build/tsc PASS.
Pre-existing hashes unchanged: `preflight.py` `9469d33f…`,
`set_shot_prompts.py` `380ee4d7…`.

Stage 4D delta on top of uncommitted Stage 4A–4C:
```
backend/app/api/shots.py       # prompt_snapshot/render_blockers query dedupe
backend/app/api/series_runs.py # reuse current revision in blocked_reason
backend/app/api/worker.py      # claim reuses _job_inputs result
docs/REPORTS/WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md (new)
```
No new dependencies, no UI changes, no migrations.

## 2. Benchmark methodology

- **DB:** isolated read-only copy
  `mary_studio_restore_check_20261109T153630Z` (not production).
- **Transport:** direct SQLAlchemy sessions; `before_cursor_execute` counts
  statements; each iteration gets a fresh `Session` (identity-map warm per call,
  like a request session).
- **Latency:** `time.perf_counter`, 40 repetitions for `GET /api/shots/{id}`,
  20 for `GET /api/jobs`/`_job_inputs`; values sorted; p50 = median,
  p95 = 95th percentile; warm-up via first calls.
- **Data:** a rich shot with compositions/attempts/references; 94 jobs; 68 shots.
- **EXPLAIN:** `EXPLAIN (ANALYZE, BUFFERS)` on the isolated DB.
- **CPU:** synthetic 576×1024 `compare_seam` ×20, `/usr/bin/time -l` for peak RSS;
  `audio_diagnostics` full read-only scan.
- **Frontend:** production build output sizes; API response bytes for `/api/jobs`.
  No browser profiler is installed, so render profiling is **NOT VERIFIED**.

Limitations: restore DB is small (94 jobs/68 shots); EXPLAIN seq scans reflect small
tables, not production scale. Latency differences of a few milliseconds are
within noise; query counts are the reliable metric here.

## 3. Before/after measurements

| Workload | Before | After | Effect |
|---|---|---|---|
| `GET /api/shots/{id}` rich shot | **12 queries**, exploratory p50 4.47 ms (15 reps) | **11 queries**, p50 4.04 ms, p95 7.98 ms (40 reps) | **−1 query**; latency within noise; response ~8.6 KB |
| `GET /api/jobs?limit=50` | 1 query, p50 1.6 ms, 23 699 B | unchanged | no bottleneck |
| `GET /projects/{id}/scenes` | 3 queries, p50 1.16 ms | unchanged | no N+1 |
| `_job_inputs()` | 3 queries, p50 1.0 ms | unchanged per call | claim path now calls it once |
| claim input preparation | 2 × `_job_inputs` = **6 queries** | **3 queries** | **−3 queries** |
| `compare_seam` 576×1024 | 18.9 ms, 35 MB RSS | unchanged | acceptable CPU; no change |
| `audio_diagnostics` 198 audio rows | 0.35 s, 75 MB RSS | unchanged | acceptable; no change |
| UI JS bundle | 405.62 kB | 405.62 kB | unchanged |

`GET /api/shots/{id}` after change: 11 queries, p50 4.04 ms, p95 7.98 ms,
min 3.42 ms, max 25.18 ms (one cold outlier).

## 4. Confirmed bottlenecks

1. **Duplicate prompt-history read in `GET /api/shots/{id}` and series readiness.**
   `get_shot` loaded current motion revision, then all prompt revisions, then
   `render_blockers` re-read current; prompt history was read twice. Series did
   `render_blockers` + current again.
2. **Claim called `_job_inputs` twice**: once before attempt creation and again
   for the response. Each call reads job, shot and start artifact (3 queries).
3. **Missing DB indexes** (confirmed by `pg_indexes`, not fixed — migration
   prohibited): `render_attempts.shot_id` and `artifacts.attempt_id` have no
   indexes; `jobs.created_at` has no index. EXPLAIN on the tiny DB still shows
   seq scans; this is a **proposal**, not a migration.
4. **No confirmed frontend CPU bottleneck**: JobsPage response is 23.7 KB / 1
   query every 5 s; bundle unchanged. No `memo`/cache added.

## 5. Optimizations performed

1. **`prompt_snapshot()`** in `shots.py`: loads prompt history once, selects the
   current revision from that list, with a defensive fallback for a malformed
   current id. `get_shot`/list prompts use it; `render_blockers()` accepts an
   optional already-loaded revision, so series passes its current revision.
   Result: `get_shot` 12 → 11 queries; series readiness does not double-read.
2. **Claim reuses `_job_inputs`.** The same inputs object is returned in
   `WorkerClaimOut` instead of re-querying shot/artifact. Result: claim input
   preparation 6 → 3 queries; no payload semantics change.
3. No other code changed for performance.

## 6. Measured effect and limitations

- Query count reductions are deterministic: **−1** for rich shot detail, **−3**
  for claim input preparation.
- Latency did not show a stable, material improvement (4.47 → 4.04 ms p50 is
  within run-to-run noise; p95 has a cold outlier). We do **not** claim a speedup
  beyond query reduction.
- The restore DB is small; index effects would only appear at production scale.
- No browser profiling; frontend claims are bundle/response-size based only.

## 7. Rejected optimizations and reasons

| Proposal | Reason rejected |
|---|---|
| Add indexes via migration | Migrations/DB writes forbidden; create a separate migration proposal (`render_attempts.shot_id`, `artifacts.attempt_id`, `jobs.created_at`) |
| Cache mutable API responses | Invalidation complexity/risk; no measured need |
| Split `shots.py`/`worker.py`/`ltx_worker.py` | Performance gain unproven; high regression risk in a performance pass |
| React.memo/useMemo everywhere | No browser/profile evidence; avoid cargo-cult |
| NumPy rewrite of `compare_seam` | 19 ms/576×1024 is acceptable; new dependency not justified |
| Lower `/api/jobs` limit or change polling | Would change UI behavior without measured need |
| Background job/cache framework | No proven bottleneck; dependencies forbidden without justification |

## 8. SQL query counts / EXPLAIN

| Endpoint/path | Queries |
|---|---:|
| `GET /api/shots/{id}` rich | **11** (was 12) |
| `GET /api/jobs` | 1 |
| `GET /projects/{id}/scenes` | 3 |
| `_job_inputs` | 3 |
| claim input preparation | **3** (was 6) |

EXPLAIN findings on isolated DB:
- `prompt_revisions` uses `uq_prompt_revisions_shot_type_version` (good).
- `shot_references`/`shot_compositions` have shot-leading unique indexes.
- `render_attempts.shot_id` — **no index**, seq scan.
- `artifacts.attempt_id` — **no index**, seq scan.
- `jobs.created_at` — no index; recent-50 sort is tiny now.
- **No index/migration was applied.** Proposal only.

## 9. CPU/memory results

| Workload | p50 / wall | Peak RSS |
|---|---:|---:|
| `compare_seam` 576×1024 | 18.9 ms | 35 MB |
| `audio_diagnostics` (198 rows) | 0.35 s | 75 MB |
| `_job_inputs` | 1.0 ms / 3 queries | n/a |

No memory-guard/admission thresholds changed.

## 10. Frontend bundle/polling findings

- Production build: 405.62 kB JS / 114.00 kB gzip; 15.08 kB CSS.
- `GET /api/jobs?limit=50`: 23 699 B, 1 query, p50 1.6 ms.
- Polling every 5 s ≈ 4.7 KB/s per open JobsPage; acceptable on localhost.
- `JobsPage` already avoids loading flicker and stale responses (Stage 4A–4C).
- No browser render profiling; **NOT VERIFIED** for re-render counts.

## 11. Continuation metrics compatibility

- `compare_seam()` output schema and numerical semantics unchanged.
- `ALGORITHM_VERSION` remains **`seam_mask_v1`**.
- Stage 4A–4C made `evaluate_seam` use `centroid_max`/`min_confidence`; this is
  included in the Stage 4D baseline, not a new 4D change.
- No historical metrics are stored or automatically recalculated.
- Q-08 edge behavior remains tested; no new algorithm version needed because
  `compare_seam` itself did not change.

## 12. Regression gate

| Check | Result |
|---|---|
| Backend | **400 passed** |
| Root | **124 passed** |
| UI | **14 passed** |
| UI build | **PASS**, 405.62 kB JS |
| TypeScript | **PASS** |
| `make verify` | **PASS** |
| `alembic check` | **No new upgrade operations** |
| `git diff --check` | clean |
| Stage 1/2 safety tests | PASS (included in 400) |
| Q-01/Q-02/Q-08 tests | PASS |
| API/DB/UI contracts | unchanged |

## 13. Security/safety/integrity

- No real tokens in diff; `.env` not staged/read/committed.
- Pre-existing dirty hashes unchanged.
- No production DB/storage writes, migrations, cleanup, approve/reject.
- Production: 6 projects / 68 shots / 94 jobs / 167 attempts / 363 artifacts /
  18 573 events / 44 approved refs / 22 approved attempts / 0 active / 0 running.
- ComfyUI stopped; no prompts; no GPU/MLX.
- Restore-check: **PASS** (25 tables, 0 mismatches).

## 14. Residual issues

- Missing indexes listed in §8 require a separate migration proposal.
- Browser/render profiling absent; frontend performance remains partly
  **NOT VERIFIED**.
- `get_shot` still performs 11 queries at small scale; future index/migration or
  read-model work should be measured at realistic data volume.
- Claim end-to-end latency was not benchmarked against a live worker; query-count
  reduction is the evidence.
- Large modules/debt from Stage 4A–C remains; no risky split in 4D.
- No Stage 5 work started.

## 15. GO/NO-GO

- **Stage 4D: GO** for the performed safe query deduplication and claim input
  reuse; regression gate PASS, contracts/safety/integrity preserved.
- **Index migration: separate proposal / NO-GO for this pass** (migration
  prohibited).
- **Performance claims:** only query-count reductions; no material latency claim.
- No commit/push/merge.

**STOP — awaiting review. Stage 5/live GPU work not started.**
