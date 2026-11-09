# STAGE 1/2 — COMMIT MANIFEST (for separate approval)

> **No commit was made.** This is the review list for a later, explicitly approved
> commit. HEAD remains `c7acd02`; working tree contains Stage 1, 2 and 3 edits.
> Stage 3 edits touch several of the same files; a Stage 1/2-only commit requires
> partial staging (or a later combined decision). Pre-existing dirty/untracked
> files are excluded and unchanged.

## 1. Stage 1 — security/backup

New:
- `backend/app/auth.py`
- `backend/app/version.py`
- `backend/app/api/session.py`
- `backend/app/api/scope.py`
- `backend/tests/test_auth.py`
- `backend/tests/test_scope.py`
- `docs/REPORTS/WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md`

Modified:
- `backend/app/config.py`, `backend/app/main.py`, `backend/app/api/{exports,jobs,production_plans,reference_assets,schemas,series_runs}.py`
- `backend/tests/{conftest,test_artifacts_api,test_health,test_render_agent_status,test_series_runs}.py`
- `mary.sh`, `ui/vite.config.ts`, `ui/src/api/client.ts`, `ui/src/main.tsx`
- `ui/src/components/{ContinuationPanel,MouthAnimationPanel,ReferencePicker}.tsx`
- `ui/src/hooks/useReferenceReview.ts`, `ui/src/pages/{CharacterDetailPage,LibraryPages,ShotsPage}.tsx`
- `backend/.env.example`, `docs/DECISIONS.md`

## 2. Stage 2 — reliability/memory

New:
- `worker/memory.py`
- `backend/app/lifecycle.py`
- `backend/tests/test_job_lifecycle.py`
- `ui/src/jobState.ts`, `ui/tests/jobState.test.ts`
- `docs/REPORTS/WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md`

Modified:
- `worker/thermal.py`, `worker/ltx_worker.py`, `pipeline/comfyui/client.py`
- `backend/app/api/{jobs,worker,shots,series_runs,shot_schemas,render_agent}.py`
- `backend/app/{config,main}.py`, `backend/app/api/jobs.py`
- `backend/tests/{test_queue,test_series_runs,test_continuation_provenance,test_render_agent_status}.py`
- `tests/{test_thermal_gate,test_ltx_worker}.py`
- `ui/src/components/JobProgress.tsx`, `ui/src/pages/{SeriesRunPage,ShotDetailPage}.tsx`
- `ui/src/attemptMeta.ts`, `ui/src/api/{client,types}.ts`
- `docs/DECISIONS.md`

## 3. Shared with Stage 3 (do not commit as Stage 1/2 without partial staging)

`backend/app/api/{projects,characters,shots,jobs,shots,shot_schemas,exports}.py`,
`backend/app/{main,assembly,config}.py`, `backend/app/api/render_agent.py`,
`backend/tests/{test_queue,test_series_runs,test_mouth_animation,test_viseme_blend,test_shots_api}.py`,
`ui/src/{App.tsx,api/client.ts,api/types.ts,attemptMeta.ts,main.tsx}`,
`ui/src/pages/{ShotsPage,ShotDetailPage,ExportPage,SeriesRunPage,CharacterListPage,CharacterDetailPage}.tsx`,
`ui/src/components/{ReferenceCard,JobProgress}.tsx`, `docs/DECISIONS.md`,
`README.md`, `docs/ROADMAP_MARY_STUDIO.md`, `docs/OPEN_QUESTIONS.md`.
Stage 3 adds lifecycle/export/security UI on top; review together before any commit.

## 4. Explicitly excluded (pre-existing dirty/untracked, untouched)

- **Dirty baseline:** `backend/app/preflight.py` (`9469d33f…`),
  `backend/app/set_shot_prompts.py` (`380ee4d7…`) — hashes unchanged.
- **Unrelated untracked:** `docs/REPORTS/WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md`,
  `WP_NINE_LIVES_REBOOT_REPORT.md`, `WP_VIDEO_CONTINUATION_01/02B_REPORT.md`,
  `docs/REPORTS/assets/*`, `docs/Spherical_Horse_S1_Render_Manifest.json`,
  `docs/WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md`, `docs/cats/zoombies/`,
  `docs/horse/`, `docs/nine_lives/`.
- Never commit: `.env`, token files, `runtime/`, `storage/`, backups.

## 5. Verification before commit

- `make verify` (compile + backend/root/UI + typecheck) — PASS.
- `alembic check` — no new operations.
- `git diff --check` — clean.
- Production counts/approved/hashes unchanged (see Stage 3 report).
- No migration, no cleanup, no push/merge.
