# WP-LTX-FAST-01 — TEST RESULTS

> Branch `feature/wp-ltx-fast-01`. Final local regression after code/runtime changes.

| Suite | Result |
|---|---|
| Backend pytest | **415 passed**, 2 warnings |
| Root pytest | **133 passed** |
| UI unit | **14 passed** |
| Browser E2E (Stage 5 + 6F) | **2 passed** |
| UI build | **PASS** (416.67 kB JS) |
| Compileall | PASS |
| `git diff --check` | clean (tracked changes) |
| ComfyUI import/startup | PASS, v0.47.0 |
| Custom node object_info | PASS, 13 required inputs incl. stage/teacache |
| Real GPU smoke | PASS |
| Alembic | no new WP migration; production 0011 / 0012 still unapplied (expected `check` failure) |
| Cold full regression after runtime update | PASS |

## New tests

- `tests/test_render_profiles.py` — profile mapping, fail-closed unknown profile,
  template application/non-mutation, TeaCache/distilled rejection.
- `backend/tests/test_render_profiles.py` — API `render_profile` frozen in job
  payload; unknown profile 422.
- `tests/test_render_metrics.py` — JSONL metrics; arbitrary fields/secrets are not
  persisted; Metal unavailable explicitly null.
- Existing `tests/test_ltx_adapter.py` — explicit width/height and invalid sizes.
- Existing `tests/test_ltx_worker.py` — quick explicit dimensions and worker path.

## Regression notes

- Test DB `mary_studio_test` was recreated/upgraded to `0012_quick_generations`
  by the existing isolated fixture; production DB was not touched.
- Browser fixtures under `/tmp/mary-stage5-fixtures` were regenerated after the
  filesystem cleanup; this is test data only.
- No test was weakened or deleted.

## Commands

```bash
cd backend && .venv/bin/python -m pytest
python -m pytest tests
cd ui && npm test -- --run
cd ui && npm run build
make verify
cd ui && npx --no-install playwright test --config playwright.config.ts
```

## Not covered

- No automated visual quality assertion; contact sheets require human review.
- No two-stage/TeaCache/FP16 GPU run completed.
- No production migration/deployment test.
