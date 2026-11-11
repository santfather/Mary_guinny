# STAGE 4 CHANGES — MANIFEST (Quality-07 + Performance-08)

> Baseline: checkpoint `3692370`. These changes are **uncommitted**; no commit,
> push or merge was performed. Pre-existing dirty files are excluded:
> `backend/app/preflight.py` (`9469d33f…`), `backend/app/set_shot_prompts.py`
> (`380ee4d7…`).

## Stage 4A–4C — Quality-07

Tracked:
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
```
New:
```
ui/src/errorMessage.ts
docs/REPORTS/WP_MARY_STUDIO_QUALITY_07_REPORT.md
```

## Stage 4D — Performance-08

Delta on top of the above:
```
backend/app/api/shots.py       # prompt_snapshot / optional revision
backend/app/api/series_runs.py # reuse current revision in blockers
backend/app/api/worker.py      # claim reuses _job_inputs
docs/REPORTS/WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md
```

## Stage 5 additions (separate acceptance work)

```
backend/tests/test_storage_paths.py
ui/playwright.config.ts
ui/e2e/stage5.spec.ts
docs/REPORTS/WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md
.gitignore                     # ignores Playwright test-results/report
```

## Excluded from this manifest

- 2 pre-existing dirty files (hashes above).
- Unrelated untracked audit/continuation reports, contact sheets,
  `docs/cats/zoombies`, `docs/horse`, `docs/nine_lives`, master plan,
  Spherical Horse manifest.
- `.env`, tokens, runtime/storage/backups, DB dumps/weights.

No production DB/storage writes or migrations were made.
