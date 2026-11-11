# WP-MARY-STUDIO-ACCEPTANCE-09 — STAGE 5 REPORT

> **Date:** 2026-11-09, 19:55–20:35 Europe/Warsaw.
> **Branch:** `fix/wp-stabilize-02-test-isolation`.
> **HEAD:** `36923705f579a575cd6209dd47dcf0b7708eace3` (unchanged; no commit).
> **Scope:** browser/user acceptance, worker lifecycle CPU/mock, security, full regression.
> **No GPU, ComfyUI, MLX, migrations, production writes, approve/reject of production assets, push or merge.**

## 1. Baseline

- HEAD unchanged; Stage 4A–4D changes remain uncommitted.
- Pre-existing hashes unchanged: `preflight.py` `9469d33f…`,
  `set_shot_prompts.py` `380ee4d7…`.
- Backup restore-check: **PASS**, 25 tables, 0 mismatches.
- Active jobs / running attempts: **0 / 0**; ComfyUI port 8188 stopped.
- Stage 4 manifest: `docs/REPORTS/STAGE_4_CHANGES_MANIFEST.md`.

## 2. Browser E2E — PASS

**Environment:** Playwright `1.62.1` installed locally with
`npm install --no-save --package-lock=false --cache /tmp/npm-cache-stage5`.
Chromium browser was already in the local Playwright cache (`chromium-1234`);
no system package or production configuration changed. `ui/package.json` and
lockfile were not modified. Test runner files are untracked (`ui/e2e/`,
`ui/playwright.config.ts`).

**Isolation:** backend at `127.0.0.1:8001` with `mary_studio_test` DB and
`/tmp/mary-stage5-storage-20261109`; frontend Vite at `127.0.0.1:5174` with
test tokens; reaper disabled. Both stopped after the test. No production DB,
storage or assets touched.

**Command:** `cd ui && npx --no-install playwright test --config playwright.config.ts --reporter=list`

**Result:** **1 passed** in 13.9 s, Chromium headless.

Scenarios actually exercised in the browser:
- create project, select it;
- create character;
- create scene, rename scene, create shot with frames/FPS;
- edit shot frames/FPS;
- create prompt v1 and v2, see version history/current;
- see non-ready state (`не готов`);
- create approved reference/composition/keyframe through API fixtures, reload,
  see `render-ready`;
- invalid seed error is displayed;
- queue render, mock worker claim/upload/complete;
- review and approve video attempt;
- export **30 FPS** and **24 FPS** through the UI;
- cancel pending job, retry, cancel again via JobProgress;
- JobsPage polling for 5.5 s without loading flicker;
- reject a second completed test video attempt (`Требует изменений`).

No production artifact was approved/rejected.

## 3. Worker lifecycle acceptance — PASS (CPU/mock/replay)

No real ComfyUI was used. Targeted suites:
- `backend/tests/test_job_lifecycle.py`, `test_queue.py`,
  `test_continuation_provenance.py`, `test_series_runs.py` — **56 passed**;
- root `tests/test_ltx_worker.py`, `tests/test_thermal_gate.py` — **97 passed**.

Covered:
- fail-closed when ComfyUI queue is unavailable/malformed/timeout;
- singleton `flock` and second-claim prevention;
- lease expiration and grace reaper (orphan attempt closure);
- `cancel_requested`, cancel twice, cancel vs complete;
- retry failed/lease-expired/exhausted and project scope;
- terminal job/attempt consistency;
- immutable render payload, seed/provenance/current prompt;
- simulated crash/recovery via state + `/history`/`/queue` mocks.

No worker/ComfyUI process was started.

## 4. Security acceptance — PASS

Targeted: `test_auth.py`, `test_scope.py`, new `test_storage_paths.py` —
**27 passed**.

Covered:
- user token vs worker token isolation; worker token cannot access public API;
- Host/Origin/Sec-Fetch-Site behavior; no-auth 401;
- project-scope on jobs/references/audio/export;
- upload size/MIME/sha256 validation; reference image limits;
- storage-key traversal rejection: `..`, absolute paths, `//`, `./`, backslash,
  NUL, empty segments (new regression test);
- experimental mouth/viseme preview cannot be approved (409);
- no real token values in diffs; `.env` not staged.

## 5. Defects found/fixed

No application defect was found in Stage 5. The browser test initially needed
three test-only fixes:
1. active project button is `Текущий` after creation, not `Выбрать`;
2. `Название` needed exact matching because the scene form coexists with
   `Название прогона`;
3. the reject scenario had to navigate back to the shot before the second mock
   render.

A new regression test `backend/tests/test_storage_paths.py` documents the
existing storage traversal protection. Playwright outputs are now gitignored.

## 6. Full regression gate — PASS

| Check | Result |
|---|---|
| Backend | **409 passed**, 2 warnings |
| Root | **124 passed** |
| UI unit | **14 passed** |
| Browser E2E | **1 passed** (Chromium headless) |
| UI build | **PASS**, 405.62 kB JS / 15.08 kB CSS |
| TypeScript | **PASS** |
| `make verify` | **PASS** |
| Alembic check | **No new upgrade operations** |
| `git diff --check` | clean |
| Q-01/Q-02/Q-08 tests | PASS (inside 409) |
| Stage 1/2 safety tests | PASS (inside 409) |

Backend count increased from 400 to **409** only by the new storage-path tests;
no existing test was removed or weakened.

## 7. API/DB/UI contracts

- No endpoint/HTTP status/JSON schema changes in Stage 5.
- No DB schema/migration changes.
- No UI route or workflow changes.
- Render payload/seed/provenance/lifecycle/project-scope unchanged.
- Test-only files: `ui/e2e/stage5.spec.ts`, `ui/playwright.config.ts`,
  `backend/tests/test_storage_paths.py`; `.gitignore` ignores Playwright artifacts.

## 8. Git / uncommitted state

- HEAD: `3692370` (no commit).
- Stage 4 changes remain uncommitted; manifest:
  `docs/REPORTS/STAGE_4_CHANGES_MANIFEST.md`.
- Stage 5 adds the test/config files and this report; pre-existing dirty files
  and unrelated untracked assets remain untouched.
- No push/merge; no cleanup.

## 9. Remaining limitations

- Browser E2E is Chromium headless only; no WebKit/Firefox, mobile, screen-reader
  or visual-regression pass.
- E2E uses one isolated project and mock worker; it does not prove live
  ComfyUI/GPU behavior.
- Live worker recovery, single-render reconciliation and GPU quality remain
  **NOT VERIFIED**.
- 197 historical `project_audio` blobs remain missing; no cleanup/restore.
- Existing gaps: per-shot preset, legacy unscoped project audio, mixed source
  FPS, trim/order UI, no ESLint/ruff/coverage/CI.
- Playwright installed with `--no-save`; a future clean environment needs the
  documented install command (dependency intentionally not added to package.json).
- Stage 4/5 changes are uncommitted.

## 10. GO/NO-GO

| Target | Decision |
|---|---|
| Local CPU user workflow / browser acceptance | **GO** |
| Worker lifecycle/security acceptance (mock) | **GO** |
| **Next stage True Extend** | **NO-GO** |
| Live GPU preview | **NO-GO** until separate architecture choice + explicit GPU GO |
| Full 193/241-frame continuation | **NO-GO** |
| Push/merge | not performed |

True Extend remains blocked by the architecture choice (A/B/C), no node/workflow
integration, no live GPU quality/AV/seam acceptance, and no separate GPU approval.
The CPU/browser acceptance baseline is ready for that decision; it is not a GO
for GPU work.

**STOP — awaiting architecture/GPU decision.**
