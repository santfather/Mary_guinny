# WP-UI-REDESIGN-R5 — Takes / Compare

**Status:** partial — structured metrics table added; synchronized playback not added.

## Delivered
- `attemptMetrics()` parses existing render/thermal metadata into 12 stable rows:
  duration, render time, peak memory, min available, swap, pressure, preset,
  resolution, frames, FPS, seed, face similarity (placeholder).
- Comparison region renders side-by-side metrics and highlights the best value
  per numeric row.
- Unit tests cover row stability and no NaN/undefined output.

## Not done
No synchronized play/pause or ArcFace; both need new backend outputs.

## Verification
`npm test` 21 passed; build PASS; e2e 2/2.
Screenshot: `docs/REPORTS/ui-redesign/r5/attempts.png`.
