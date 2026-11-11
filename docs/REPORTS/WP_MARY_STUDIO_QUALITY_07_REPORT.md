# WP-MARY-STUDIO-QUALITY-07 — STAGE 4A–4C REPORT

> **Date:** 2026-11-09, 18:20–19:10 Europe/Warsaw.
> **Branch:** `fix/wp-stabilize-02-test-isolation`.
> **Baseline HEAD:** `36923705f579a575cd6209dd47dcf0b7708eace3`.
> **Scope:** Stage 4A audit + 4B backend/worker + 4C frontend. **Stage 4D not started.**
> **No commits, push, merge, GPU, ComfyUI, migrations or production writes.**

## 1. Git baseline and changed files

Baseline checkpoint hashes:
- `backend/app/preflight.py` — `9469d33f…` (unchanged);
- `backend/app/set_shot_prompts.py` — `380ee4d7…` (unchanged).

Stage 4 changed tracked files (30) and added `ui/src/errorMessage.ts`; no new
dependencies. Full list:

```
backend/app/api/jobs.py
backend/app/api/series_runs.py
backend/app/api/shots.py
backend/app/api/worker.py
backend/app/audio_diagnostics.py
backend/app/continuation_metrics.py
backend/app/lifecycle.py
backend/tests/test_series_runs.py
worker/thermal.py
ui/src/components/CompositionEditor.tsx
ui/src/components/ContinuationPanel.tsx
ui/src/components/JobProgress.tsx
ui/src/components/MouthAnimationPanel.tsx
ui/src/components/ReferenceLightbox.tsx
ui/src/components/ReferencePicker.tsx
ui/src/components/ScenePlanEditor.tsx
ui/src/components/ScenePlanPanel.tsx
ui/src/components/ShotReferences.tsx
ui/src/hooks/useReferenceReview.ts
ui/src/pages/AttemptsPage.tsx
ui/src/pages/CharacterDetailPage.tsx
ui/src/pages/CharacterListPage.tsx
ui/src/pages/ExportPage.tsx
ui/src/pages/JobsPage.tsx
ui/src/pages/LibraryPages.tsx
ui/src/pages/PlanPage.tsx
ui/src/pages/ProjectsPage.tsx
ui/src/pages/SeriesRunPage.tsx
ui/src/pages/ShotDetailPage.tsx
ui/src/pages/ShotsPage.tsx
ui/src/errorMessage.ts (new)
```

Pre-existing checkpoint files remain modified/untracked and untouched:
`preflight.py`, `set_shot_prompts.py`, audit/continuation reports, contact
sheets, `docs/cats/zoombies`, `docs/horse`, `docs/nine_lives`, master plan.

## 2. Findings (severity + evidence)

| ID | Sev | Finding | Evidence | Resolution |
|---|---|---|---|---|
| Q-01 | **P1** | Series readiness used latest prompt while payload builder used the selected `current_prompt_revision_id`; a series could be declared ready for one prompt and queue another | `series_runs.blocked_reason` + `_motion_revision` vs `build_render_payload`/`current_motion_revision` | Fixed; shared helpers and regression test |
| Q-02 | **P2** | Claim provenance duplicated between `_job_inputs` and `claim`; snapshot/legacy fallback could drift | `backend/app/api/worker.py` | Fixed with `_attempt_parameters` |
| Q-03 | **P2** | Job project-scope check duplicated in `list_job_events` | `backend/app/api/jobs.py` | Fixed with `_require_job_scope` |
| Q-04 | **P2** | 32 copies of `error instanceof Error ? … : String(…)` in UI | `ui/src` grep | Fixed with `errorMessage` |
| Q-05 | **P2** | `#/jobs` used `useAsync.reload` every 5 s; each poll switched to loading state | `JobsPage` | Fixed: local polling + request-id |
| Q-06 | **P2** | `JobProgress`/`ExportPage` could apply stale responses after job/project change | `JobProgress`, `ExportPage` | Fixed: request-id / active guard |
| Q-07 | **P2** | Dead imports (`datetime` in jobs, `PromptRevision` in series, `_append_event`/`func` in lifecycle, `GIB` in thermal) | AST import scan | Fixed |
| Q-08 | **P2** | `SeamThresholds.centroid_max`/`min_confidence` were declared but ignored | `continuation_metrics.evaluate_seam` | Fixed; threshold checks now used |
| Q-09 | **P3** | Very large modules remain (`shots.py` 1284, `ltx_worker.py` 1302, `thermal.py` 1075, `worker.py` 847, `ShotDetailPage` 679) | `wc -l` | Deferred; splitting now would add risk |
| Q-10 | **P3** | `useAsync` has timeout/cancelled state guard but no AbortController passed to fetch | `useAsync.ts` | Deferred; request timeout exists |
| Q-11 | **P3** | Per-shot preset, unscoped legacy project audio, mixed `source` FPS, trim/order UI, lint/coverage/CI | Stage 3 report | Deferred; documented |

No P0 findings. No failing behavior required an architecture/contract change.

## 3. Fixes and reasoning

1. **Q-01 — one source of truth for render readiness.**
   `current_motion_revision()` and `render_blockers()` in `shots.py` are now used
   by `get_shot`, `build_render_payload`, and `series_runs.blocked_reason`.
   This preserves missing-start/missing-prompt/missing-reference behavior while
   ensuring the selected prompt is the one snapshotted. Added
   `test_series_uses_current_prompt_revision_snapshot`.

2. **Q-02 — one attempt-provenance builder.**
   `_attempt_parameters()` consumes the same `_job_inputs()` result served to the
   worker, so `provenance`, prompt revision id/version/hash, preview and seed
   cannot diverge. Snapshot and legacy fallback tests remain green.

3. **Q-03 — scope helper reuse.**
   `list_job_events` now calls `_require_job_scope`, matching list/get/cancel/retry.

4. **Q-04 — UI error policy.**
   New `ui/src/errorMessage.ts`; all 21 files that formatted errors manually now
   use it. Same output (`Error.message`, otherwise `String`), one policy.

5. **Q-05/Q-06 — polling correctness.**
   JobsPage no longer flickers through loading every 5 s; it keeps the last data
   and uses a request-id. JobProgress and project-audio loading ignore stale
   responses after route/project changes.

6. **Q-07 — imports/dead code.**
   Removed unused imports; no behavior change.

7. **Q-08 — seam thresholds.**
   `centroid_max` now checks per-axis centroid framing; `min_confidence` gates the
   confidence level. Tests still pass.

## 4. Reuse instead of new copies

- Series now reuses `current_motion_revision`/`render_blockers` instead of a
  parallel `_motion_revision` + readiness implementation.
- Claim provenance reuses `_job_inputs` instead of re-reading payload/fallback.
- `list_job_events` reuses `_require_job_scope`.
- UI uses one `errorMessage` helper instead of 32 local expressions.
- Existing `JobProgress`/Stage 2 state helpers remain the source for job actions.

## 5. Removed/simplified abstractions

- Removed `series_runs._motion_revision` (duplicate of current prompt query).
- Removed dead imports and the unused `GIB` thermal import.
- Removed duplicated scope/error/provenance formatting.
- Used existing `current_motion_revision` instead of adding a new repository layer.

## 6. New abstractions

- `errorMessage()` — one UI error policy.
- `_attempt_parameters()` — one worker attempt-provenance builder.
- Public `current_motion_revision()`/`render_blockers()` — existing domain queries
  exposed for reuse, not a new layer.

No Clean Architecture/Repository/DI framework added.

## 7. Deferred risky changes

- Splitting `shots.py`, `worker.py`, `ltx_worker.py`, `thermal.py`,
  `ShotDetailPage.tsx` into modules/components. High regression risk; needs
  dedicated behavior-preserving WP.
- AbortController propagation through every API call; current 15 s timeout and
  stale-state guards are sufficient for this pass.
- Per-shot preset persistence, project-audio legacy scope, mixed source-FPS
  policy, trim/order UI.
- Playwright/browser E2E (not installed), lint/coverage/CI.
- Any GPU/ComfyUI/True Extend work.

## 8. Regression evidence

| Check | Result |
|---|---|
| Backend `pytest -q` | **400 passed**, 2 warnings |
| Root `pytest tests -q` | **124 passed** |
| UI `npm test` | **14 passed** |
| UI `npm run build` | **PASS**, 405.62 kB JS / 15.08 kB CSS |
| UI `tsc --noEmit` | **PASS** |
| `make verify` | compile + backend/root/UI + typecheck PASS |
| `alembic check` | **No new upgrade operations** |
| `git diff --check` | clean |
| Targeted | series current-prompt, queue/legacy provenance, job lifecycle, metrics, UI tests |

No tests were removed or weakened; one characterization test was added.

## 9. API/DB/UI contract preservation

- No endpoint, HTTP status, JSON schema or worker-protocol changes.
- No DB schema/migration changes; `alembic check` clean.
- Render payload fields, seed/provenance, lifecycle transitions, approve/reject
  and project-scope behavior are unchanged.
- UI routes and workflows unchanged; only error/polling/response-staleness internals.

## 10. Security/safety verification

- Real token values: **not found** in diff; `.env` not staged/committed (ignored).
- No production DB dump, weights, runtime logs or large files in diff.
- Auth/project-scope/approve guards unchanged; Stage 1/2 tests pass.
- `preflight.py`/`set_shot_prompts.py` hashes unchanged.
- No GPU/ComfyUI process started; port 8188 stopped; active jobs 0.

## 11. Production integrity (read-only)

| Metric | Before / after |
|---|---:|
| Projects / shots | 6 / 68 |
| Jobs / attempts / artifacts | 94 / 167 / 363 |
| Events | 18 573 |
| Approved references / attempts | 44 / 22 |
| Active jobs / running attempts | 0 / 0 |
| ComfyUI prompts | none; stopped |
| Stage 1 restore-check | PASS, 25 tables, 0 mismatches |

No production DB/storage/approved writes, migrations, cleanup or backfill.

## 12. Residual technical debt

- Large orchestration modules still mix transport, domain queries and payload
  assembly (`shots.py`, `worker.py`, `ltx_worker.py`, `thermal.py`).
- `useAsync` has no AbortSignal; in-flight requests still run to timeout.
- Preset is worker-global; project audio legacy scope; source FPS mixed policy;
  trim/order UI; no browser E2E/lint/coverage/CI.
- Some `P3` local patterns remain in older UI components.

## 13. Stage 4D proposals (not started)

Only after explicit approval, measure/profile:
- `GET /api/shots/{id}` query count/N+1 (prompts, attempts, compositions, refs);
- `JobsPage` polling payload size and 5 s cadence;
- `audio_diagnostics` full scan and `continuation_metrics` pixel loops;
- worker claim input queries and prompt fallback;
- export FFmpeg process startup/encoding.
No performance changes were made in this pass.

## 14. GO/NO-GO

- **Stage 4A–4C: GO** — audit completed, safe P1/P2/P3 fixes applied, regression
  gate PASS, contracts and safety preserved.
- **Stage 4D: NO-GO / not started** — requires separate approval and measured
  profiling.
- No commit/push/merge was performed.

**STOP — awaiting separate Stage 4D decision.**
