# WP-MARY-STUDIO-CHECKPOINT-06 — GIT CHECKPOINT REPORT

> **Date:** 2026-11-09, 18:05–18:15 Europe/Warsaw.
> **Branch:** `fix/wp-stabilize-02-test-isolation`.
> **HEAD before:** `c7acd02b4f09ce48d87533aa023c21e925813167`.
> **HEAD after:** `36923705f579a575cd6209dd47dcf0b7708eace3`.
> **Push/merge:** not performed. **Stage 4:** not started.

## 1. Result

A **single checkpoint commit** was created because a safe three-commit split was
not possible: Stage 1/2/3 changes share functions/files and would require
reconstructing untested intermediate versions. The fallback is explicitly
allowed by the checkpoint task. No `git add .`/`-A`, no reset/clean/stash.

| Item | Value |
|---|---|
| Commit | `36923705f579a575cd6209dd47dcf0b7708eace3` |
| Subject | `chore(checkpoint): stage 1-3 security, reliability and CPU workflows` |
| Files | 84 (58 modified Stage files + 26 new Stage files) |
| Staged validation | `git diff --cached --check` clean; exact 84-file list |
| Remaining | 2 pre-existing dirty + 11 unrelated untracked + this report |
| Baseline hashes | `preflight.py` `9469d33f…`; `set_shot_prompts.py` `380ee4d7…` — unchanged |

Why not three commits: `main.py` (auth + reaper + security headers), `shots.py`
(Stage 2 immutable payload + Stage 3 prompt/lifecycle), `exports.py` (Stage 1
scope + Stage 3 FPS), `schemas.py`/`client.ts`/`types.ts`/`ShotDetailPage.tsx`
(mixed), and `DECISIONS.md` §4.25–4.27 share hunks and dependencies. Hunk-only
staging would not reproduce the tested Stage 2 snapshot (e.g. builder used
`_latest_motion_revision` before Stage 3’s `_current_prompt`).

## 2. Included files

Group counts:
- backend/app: 22
- backend/tests: 16
- docs: 9
- pipeline: 1
- root: 5
- tests (root): 2
- ui: 26
- worker: 3

Full list (from `git show --name-only HEAD`):

```
AGENTS.md
Makefile
README.md
backend/.env.example
backend/app/api/characters.py
backend/app/api/exports.py
backend/app/api/jobs.py
backend/app/api/production_plans.py
backend/app/api/projects.py
backend/app/api/reference_assets.py
backend/app/api/render_agent.py
backend/app/api/schemas.py
backend/app/api/scope.py
backend/app/api/series_runs.py
backend/app/api/session.py
backend/app/api/shot_schemas.py
backend/app/api/shots.py
backend/app/api/worker.py
backend/app/assembly.py
backend/app/audio_diagnostics.py
backend/app/auth.py
backend/app/config.py
backend/app/continuation_metrics.py
backend/app/lifecycle.py
backend/app/main.py
backend/app/version.py
backend/tests/conftest.py
backend/tests/test_artifacts_api.py
backend/tests/test_auth.py
backend/tests/test_continuation_metrics.py
backend/tests/test_continuation_provenance.py
backend/tests/test_health.py
backend/tests/test_job_lifecycle.py
backend/tests/test_mouth_animation.py
backend/tests/test_queue.py
backend/tests/test_render_agent_status.py
backend/tests/test_scope.py
backend/tests/test_series_runs.py
backend/tests/test_shots_api.py
backend/tests/test_stage3_e2e.py
backend/tests/test_stage3_lifecycle.py
backend/tests/test_viseme_blend.py
docs/DECISIONS.md
docs/OPEN_QUESTIONS.md
docs/REPORTS/STAGE_1_2_COMMIT_MANIFEST.md
docs/REPORTS/WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md
docs/REPORTS/WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md
docs/REPORTS/WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md
docs/REPORTS/WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md
docs/ROADMAP_MARY_STUDIO.md
docs/STAGE_3_E2E.md
mary.sh
pipeline/comfyui/client.py
tests/test_ltx_worker.py
tests/test_thermal_gate.py
ui/package.json
ui/src/App.tsx
ui/src/api/client.ts
ui/src/api/types.ts
ui/src/attemptMeta.ts
ui/src/components/ContinuationPanel.tsx
ui/src/components/ErrorBoundary.tsx
ui/src/components/JobProgress.tsx
ui/src/components/MouthAnimationPanel.tsx
ui/src/components/ReferenceCard.tsx
ui/src/components/ReferencePicker.tsx
ui/src/hooks/useHashRoute.ts
ui/src/hooks/useReferenceReview.ts
ui/src/jobState.ts
ui/src/main.tsx
ui/src/pages/CharacterDetailPage.tsx
ui/src/pages/CharacterListPage.tsx
ui/src/pages/ExportPage.tsx
ui/src/pages/JobsPage.tsx
ui/src/pages/LibraryPages.tsx
ui/src/pages/ProjectsPage.tsx
ui/src/pages/SeriesRunPage.tsx
ui/src/pages/ShotDetailPage.tsx
ui/src/pages/ShotsPage.tsx
ui/tests/jobState.test.ts
ui/vite.config.ts
worker/ltx_worker.py
worker/memory.py
worker/thermal.py
```

## 3. Remaining uncommitted

 M backend/app/preflight.py (pre-existing, hash 9469d33f…)
 M backend/app/set_shot_prompts.py (pre-existing, hash 380ee4d7…)
?? docs/REPORTS/WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md
?? docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md
?? docs/REPORTS/WP_VIDEO_CONTINUATION_01_REPORT.md
?? docs/REPORTS/WP_VIDEO_CONTINUATION_02B_REPORT.md
?? docs/REPORTS/assets/wp_video_continuation_02b_head_crops.jpg
?? docs/REPORTS/assets/wp_video_continuation_02b_timeline.jpg
?? docs/Spherical_Horse_S1_Render_Manifest.json
?? docs/WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md
?? docs/cats/zoombies/
?? docs/horse/
?? docs/nine_lives/
?? docs/REPORTS/WP_MARY_STUDIO_CHECKPOINT_06_REPORT.md (this report, intentionally uncommitted)

The report is intentionally created after the commit (a commit cannot contain
its own SHA) and is not included in `3692370`.

## 4. Post-commit verification

| Check | Result |
|---|---|
| Backend `pytest -q` | **399 passed**, 2 warnings |
| Root `pytest tests -q` | **124 passed** |
| UI `npm test` | **14 passed** |
| UI `npm run build` | **PASS**, 406.22 kB JS / 15.08 kB CSS |
| TypeScript (`tsc --noEmit`) | **PASS** |
| `make verify` | compile + backend/root/UI + typecheck PASS |
| `git diff --check` | clean |
| `git show --check HEAD` | clean |
| Staged/committed file count | 84 |
| Pre-existing dirty hashes | unchanged (see above) |

## 5. Secret/safety scan

- Real values from `~/.mary-studio/api-token` and `worker-token`: **not found**
  in staged or committed diff.
- `.env` in commit: **none**. Root `.env` exists but is gitignored and was not
  staged/read into the report.
- `backend/.env.example` contains only empty placeholders/documentation.
- No DB dump, private backup, model weights, runtime logs, `.mp4`, `storage/`,
  `runtime/` in status/commit.
- No files >5 MB staged.
- No user assets (`docs/cats/zoombies`, `docs/horse`, `docs/nine_lives`,
  continuation reports/contact sheets) included.
- No approved artifact/reference rows changed.

## 6. Production read-only verification

| Metric | Value |
|---|---:|
| Projects / shots | 6 / 68 |
| Jobs / attempts / artifacts | 94 / 167 / 363 |
| Events | 18 573 |
| Approved references | 44 |
| Approved attempts | 22 |
| Active jobs / running attempts | 0 / 0 |
| ComfyUI prompts | none; port 8188 stopped |
| Stage 1 restore-check | **PASS**, 25 tables, 0 mismatches |

No production DB/storage writes, migrations, cleanup, backfill or GPU runs were
performed during the checkpoint.

## 7. Known Stage 1–3 limitations

- Stage 2 ComfyUI start incident remains documented as **FAIL (deviation)**:
  MPS initialized, no prompt/model loaded, process stopped; not rewritten.
- Live GPU/ComfyUI worker recovery and single-preview quality: **NOT VERIFIED**.
- Browser E2E/Playwright: **NOT VERIFIED** (not installed; no dependency added).
- Continuation architecture: **OPEN** (True Extend vs multi-image/end-frame);
  no node/workflow implementation, no GPU preview.
- Gaps: per-shot preset persistence, unscoped legacy project audio, mixed
  `source` FPS policy, trim/order UI, lint/coverage/CI.
- One checkpoint commit instead of three; history is safe but less granular.

## 8. Continuation point tomorrow

- Stage 4 is **not started**.
- First decision: continuation architecture A/B/C (see
  `WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md`).
- Separate approvals required before: Playwright/browser E2E, one GPU preview,
  any runtime ComfyUI/custom-node changes, migrations, merge/push.
- The report may be committed separately with the next approved checkpoint.

**STOP — checkpoint fixed locally; awaiting Stage 4 instruction.**
