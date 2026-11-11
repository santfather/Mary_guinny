# WP-MARY-STUDIO-STAGE-6F — QUICK GENERATE + UNIFIED WORKFLOW

> **Date:** 2026-11-09, 20:35–22:10 Europe/Warsaw.
> **Branch:** `fix/wp-stabilize-02-test-isolation`.
> **Stage 4–5 checkpoint:** `54d95d7c1592cbc8cfc2cdd8ab10e5f9bc1f4e4f`.
> **Stage 6F:** uncommitted; no push/merge, GPU, ComfyUI, MLX, production migration or production writes.

## 1. Checkpoint and baseline

Stage 4–5 were committed after a green 409 backend / 124 root / 14 UI / browser
baseline as:

```text
54d95d7 chore(checkpoint): stage 4-5 quality, performance and acceptance
```

`backend/app/preflight.py` `9469d33f…` and `set_shot_prompts.py` `380ee4d7…`
remain unchanged and uncommitted. Unrelated untracked documents/assets remain
untouched.

## 2. Architecture map

Existing path reused unchanged:
```
UI/API queue -> Job(render_video, shot/scene) -> worker claim -> lease/heartbeat
-> ComfyUI preclaim/singleton -> memory/thermal admission -> attempt
-> artifact/storage -> events/provenance -> review/export
```

Quick Generate path:
```
#/quick -> QuickGeneration (no project/shot)
        -> Job(kind=quick_generate, quick_generation_id, no shot/scene)
        -> same worker claim/lease/singleton/preclaim/memory guards
        -> RenderAttempt(shot_id=NULL, job 1:1)
        -> Attempt artifact in content-addressed storage
        -> JobProgress/history/preview/download/repeat
```
No second worker, queue, scheduler, GPU slot or storage was added.

## 3. Reused components

- `jobs`/`events`/`render_attempts`/`artifacts` and existing storage.
- `SecurityMiddleware`, user/worker token isolation, project-scope helpers.
- `claim`/heartbeat/complete/fail/cancel/retry/reaper and lease logic.
- `pg_advisory_xact_lock` render guard, ComfyUI preclaim, memory/thermal guard.
- `worker/client.py` protocol and `worker/ltx_worker.py` orchestration.
- `pipeline/comfyui/ltx_adapter.py` workflow binding.
- `JobProgress`, `StatusBadge`, existing API client/error helper.

## 4. Changed files

Tracked:
```
backend/app/api/worker.py
backend/app/api/worker_schemas.py
backend/app/main.py
backend/app/models.py
backend/tests/test_schema.py
docs/DECISIONS.md
pipeline/comfyui/ltx_adapter.py
tests/test_ltx_adapter.py
tests/test_ltx_worker.py
ui/src/App.tsx
ui/src/api/client.ts
ui/src/api/types.ts
ui/src/hooks/useHashRoute.ts
worker/client.py
worker/ltx_worker.py
```
New:
```
backend/alembic/versions/0012_quick_generations.py
backend/app/api/quick_generations.py
backend/tests/test_quick_generations.py
ui/src/pages/QuickGeneratePage.tsx
ui/e2e/stage6f.spec.ts
docs/REPORTS/WP_MARY_STUDIO_STAGE_6F_REPORT.md
```
No `package.json`/lockfile/Playwright browser assets were added to Git.

## 5. DB/schema decisions

Migration `0012_quick_generations`:
- new `quick_generations` table (input artifact, prompt, workflow, preset, seed,
  width/height/frames/fps/cfg, parameters, created_at);
- `jobs.quick_generation_id` FK + unique;
- `ck_jobs_single_target` allows `kind='quick_generate'` with NULL scene/shot and
  requires quick_generation_id; existing project/shot jobs keep exactly one target;
- `render_attempts.shot_id` nullable for quick attempts; keyframe/job constraint
  remains.

**Production migration is NOT applied.** Isolated Test DB is at
`0012_quick_generations`; production remains `0011_mouth_calibrations`.
`alembic check` on production therefore reports “Target database is not up to
date” — this is the expected deployment gate, not a PASS. Apply only with an
explicit production migration authorization.

## 6. UI capabilities

`#/quick` / «Быстрая генерация»:
- upload PNG/JPEG or choose an image from the selected project library;
- prompt, preset `safe|wide|legacy_512`, explicit width/height, frames 8k+1,
  fps 1…60, random/fixed seed;
- workflow selector shows only the installed `ltx23_mlx_q4_i2v` (image-to-video);
- no negative prompt/steps/text-to-video controls, because the installed node
  does not support them;
- admission/memory warning from `GET /api/render-agent/status`;
- JobProgress with cancel/retry, preview, download, history and repeat;
- no fake GPU metrics or ETA.

## 7. ComfyUI integration

- Existing `LTX2MLXGenerate` + `LTX2MLXModelLoader` + `LoadImage` workflow.
- Adapter gained optional explicit `width`/`height`; existing project calls keep
  aspect-ratio behavior.
- Quick payload includes prompt, input artifact + sha256, seed, frames/fps,
  width/height, cfg, preset and workflow; worker computes workflow/model version
  from the template and records provenance.
- No ComfyUI/MLX/model/node update, no True Extend, no GPU inference.

## 8. Queue/admission guarantees and limits

- Quick jobs use the same worker claim and advisory singleton guard; guard now
  includes `quick_generate`.
- Same preclaim `/queue` fail-closed, memory/swap admission, thermal policy,
  lease/cancel/retry/reaper and terminal states.
- External ComfyUI UI can still submit prompts outside Mary Studio; global GPU
  exclusivity is **not** promised. Preclaim sees external queue entries and
  blocks new claims, but Mary does not delete/cancel foreign prompts.
- The worker must be updated/restarted to advertise `quick_generate`; old worker
  binaries will not claim Quick jobs.

## 9. Asset/storage model

- Quick input upload: isolated `POST /api/quick-generations/inputs`, image probe,
  MIME/pixel/size limits, sha256, content-addressed blob, no project/shot.
- Library image: reference blob is reused without copying bytes; project scope is
  verified before creating a `quick_input` artifact.
- Input → quick generation → job → attempt → output artifact links are explicit.
- No overwrite, no hidden project, no project reference mutation.
- Result is not yet attachable to a project; that remains a separate feature
  (would need an explicit ownership/linking policy).

## 10. Browser E2E

Isolated: test DB + `/tmp` storage + backend 8001 + Vite 5174; stopped after.
Playwright 1.62.1 was installed locally with `--no-save --package-lock=false`;
Chromium was already cached. No production config changed.

`ui/e2e/stage6f.spec.ts` passed:
- open Quick Generate; upload image;
- enter prompt, fixed seed 123, frames 73, fps 24;
- queue, mock worker claim/upload/complete;
- preview/download result and completed history;
- repeat with same prompt/seed;
- second queue → cancel → retry → cancel;
- reload history without any project.

Full browser suite `stage5.spec.ts + stage6f.spec.ts`: **2 passed** (19.0 s).

## 11. Tests / regression

| Check | Result |
|---|---|
| Backend | **413 passed** |
| Root | **127 passed** |
| UI unit | **14 passed** |
| Browser E2E | **2 passed** |
| UI build | **PASS**, 416.67 kB JS / 15.08 kB CSS |
| TypeScript | **PASS** |
| `make verify` | **PASS** |
| Test DB Alembic | `0012_quick_generations` |
| Production Alembic | `0011_mouth_calibrations` (unapplied migration gate) |
| `git diff --check` | clean |
| New Quick tests | 4 backend + 2 adapter + 1 worker |
| Legacy project jobs | full suite PASS |

## 12. Production integrity

Read-only production check after Stage 6F:
- projects 6, shots 68, jobs 94, attempts 167, artifacts 363, events 18 573;
- approved refs 44, approved attempts 22;
- active jobs 0, running attempts 0;
- ComfyUI stopped; no production migration/writes.

## 13. Known limitations

- No GPU/live ComfyUI acceptance; Quick result quality is **NOT VERIFIED**.
- Text-to-video, negative prompt and steps are not exposed because the installed
  workflow does not support them.
- Quick result attach-to-project is not implemented.
- External ComfyUI UI can bypass Mary queue.
- Production migration `0012` requires a separately approved deployment gate.
- Playwright test files are untracked and `@playwright/test` is local-only
  (`--no-save`); future clean env needs the documented install.
- Stage 6F changes are uncommitted.
- 197 missing historical `project_audio` blobs remain untouched.

## 14. GO/NO-GO

| Target | Decision |
|---|---|
| Quick Generate CPU/mock/browser workflow | **GO** |
| Existing project/shot jobs compatibility | **GO** |
| Production deployment with migration 0012 | **NO-GO until explicit migration approval** |
| Live GPU/ComfyUI Quick acceptance | **NO-GO until separate GPU GO** |
| True Extend / full continuation | **NO-GO** |
| Push/merge | not performed |

**STOP — awaiting review, production migration decision, and separate GPU approval.**
