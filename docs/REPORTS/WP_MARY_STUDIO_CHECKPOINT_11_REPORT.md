# WP-MARY-STUDIO-CHECKPOINT-11 — GIT & OBSIDIAN SYNC

> **Date:** 2026-11-09, 22:10–23:10 Europe/Warsaw.
> **Branch:** `fix/wp-stabilize-02-test-isolation`.
> **Stage 4–5 checkpoint:** `54d95d7c1592cbc8cfc2cdd8ab10e5f9bc1f4e4f`.
> **Stage 6F commit:** `057a62779a5f4987521b0667c6333f0ce48afb27`.
> **No push/merge, production migration, GPU inference, ComfyUI start or True Extend.**

## 1. Git checkpoint

Commit:

```text
057a62779a5f4987521b0667c6333f0ce48afb27
feat(quick-generate): unify standalone generation with existing worker
```

21 files committed. Stage 4–5 checkpoint `54d95d7` verified as an ancestor.

Committed files:

```text
backend/alembic/versions/0012_quick_generations.py
backend/app/api/quick_generations.py
backend/app/api/worker.py
backend/app/api/worker_schemas.py
backend/app/main.py
backend/app/models.py
backend/tests/test_quick_generations.py
backend/tests/test_schema.py
docs/DECISIONS.md
docs/REPORTS/WP_MARY_STUDIO_STAGE_6F_REPORT.md
pipeline/comfyui/ltx_adapter.py
tests/test_ltx_adapter.py
tests/test_ltx_worker.py
ui/e2e/stage6f.spec.ts
ui/src/App.tsx
ui/src/api/client.ts
ui/src/api/types.ts
ui/src/hooks/useHashRoute.ts
ui/src/pages/QuickGeneratePage.tsx
worker/client.py
worker/ltx_worker.py
```

Pre-existing dirty files were not staged and retain hashes:

```text
backend/app/preflight.py      9469d33fef074716c2f0024c402900b57363f967b3336f23b231b8e5d8bc26bf
backend/app/set_shot_prompts.py 380ee4d73beafe812bf0c5b94cdf49a23ca4fe1a5b51857ebc8b83dee6370400
```

Unrelated untracked documents/assets (checkpoint 06/audit/continuation reports,
contact sheets, Spherical Horse manifest, master plan, `docs/cats`, `docs/horse`,
`docs/nine_lives`) remain untracked. No `git add .`, clean, reset, stash, push or
merge was used.

## 2. Pre-commit checks

| Check | Result |
|---|---|
| Backend pytest | **413 passed** |
| Root pytest | **127 passed** |
| UI unit tests | **14 passed** |
| Playwright Stage 5 + Stage 6F | **2 passed** (19.1 s) |
| UI build | **PASS**, 416.67 kB JS / 15.08 kB CSS |
| TypeScript | **PASS** |
| `make verify` | **PASS** |
| `git diff --check` | clean |
| Secret pattern scan | clean |
| Asset/scanned-file check | clean |
| Isolated DB migration | upgrade → downgrade → upgrade **PASS** |

Stage 6F diff was matched against
`docs/REPORTS/WP_MARY_STUDIO_STAGE_6F_REPORT.md`; the explicit 21-file list was
the only staged delta.

### Disposable migration DB

Created `mary_studio_mig_stage6f_20261109` (isolated, not production, not the
normal Test DB). Verified:

1. `alembic upgrade head` → `0012_quick_generations`;
   `quick_generations` exists, jobs new CHECK exists, `render_attempts.shot_id`
   nullable.
2. `alembic downgrade 0011_mouth_calibrations` → quick table absent,
   `shot_id` NOT NULL, old single-target CHECK restored.
3. `alembic upgrade head` → `0012` again, new table/CHECK and nullable column.

Production DB remains `0011_mouth_calibrations`; `alembic check` correctly says
the production target is not up to date. **Migration 0012 is not applied to
production.**

## 3. Obsidian knowledge sync

Existing vault found and used (no new vault):

```text
/Users/vladislavkovalenko/Projects/My_Projects
```

The vault is outside the Git repository; these Obsidian files were not added to
the Stage 6F commit.

Existing notes studied:
- `Memory/Projects/Mary_Guiness.md` — project card, architecture/status.
- `Memory/Index.md` — project index and quick links.
- `Memory/Projects/ALL_MY_PROJECTS/progress.md` — development changelog.
- `Memory/Templates/project.md`, `Memory/Templates/decision.md`.
- `VIDEO-ORCHESTRATOR.md` — unrelated orchestrator research, not overwritten.

Updated:
- `Memory/Projects/Mary_Guiness.md` — Stage 6F status, Quick Generate section,
  key files/routes, current tests, links to architecture/roadmap and Stage 6F
  report; old 2026-11-05 status marked historical, old architecture not deleted.
- `Memory/Index.md` — quick links to architecture/roadmap.
- `Memory/Projects/ALL_MY_PROJECTS/progress.md` — 2026-11-09 checkpoint entry.

Created:
- `Memory/Projects/Mary_Guiness_Architecture.md` — current architecture:
  Mary Studio control plane + Quick Generate, separate ComfyUI runtime, shared
  worker/queue/storage/provenance, quick jobs without project/shot, external
  ComfyUI bypass limitation, DB/API/UI changes and preserved invariants.
- `Memory/Projects/Mary_Guiness_Roadmap.md` — deployment status, Stage 7
  controlled deployment + live smoke, later True Extend, separate improvements
  (attach result to project, expanded workflows, preset management).

Report link used in vault:
`file:///Users/vladislavkovalenko/Projects/Mary_Guiness/docs/REPORTS/WP_MARY_STUDIO_STAGE_6F_REPORT.md`

## 4. Architecture/roadmap recorded

- Mary Studio is the main UI/control plane; ComfyUI remains a separate runtime.
- Project production and Quick Generate share one worker, queue, singleton,
  storage, events and provenance.
- Quick jobs have `quick_generation_id` and no required project/scene/shot.
- Migration `0012`: `quick_generations`, jobs quick link/CHECK, nullable attempt
  shot_id.
- Shared memory/swap/thermal admission remains in force.
- External ComfyUI prompts can bypass Mary queue; global GPU exclusivity is not
  promised.
- Production on `0011`; `0012` unapplied; live GPU/ComfyUI not tested; True
  Extend not implemented; Quick Generate is not production-ready.

## 5. Git status after commit

```text
HEAD 057a62779a5f4987521b0667c6333f0ce48afb27
2 pre-existing modified files
12 unrelated untracked items + this checkpoint report
No upstream push; no merge.
```

The working tree was not cleaned; user assets, historical reports and the 197
missing audio blobs remain untouched.

## 6. Production integrity

Read-only after commit:

```text
projects 6, shots 68, jobs 94, attempts 167, artifacts 363, events 18 573
approved refs 44, approved attempts 22
active jobs 0, running attempts 0
ComfyUI stopped; no production migration/writes
```

Test-only data was written solely to the isolated Test DB and disposable
migration DB.

## 7. GO/NO-GO — deployment Stage 7

| Target | Decision |
|---|---|
| Controlled Stage 7 deployment planning | **CONDITIONAL GO** — only with explicit migration approval, production backup, worker restart and one live smoke test |
| Unconditional production deployment | **NO-GO** |
| Mark Quick Generate production-ready | **NO-GO** |
| Live GPU/ComfyUI acceptance | **NO-GO until separate GPU GO** |
| True Extend | **NO-GO** |
| Push/merge | not performed |

Stage 7 must start with an explicit decision on migration `0012`, not with an
automatic deployment. Live GPU quality, memory/thermal behavior and True Extend
remain unverified.

**STOP — awaiting review and explicit Stage 7 / migration approval.**
