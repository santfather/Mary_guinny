# WP-UI-REDESIGN-R2 — Overview, Projects, Casting

**Status:** implemented (main paths); Character Detail hero/tabs remain partial.
**Branch:** continuation of `wp-ui-redesign-r1`.

## Delivered
- `#/overview` route + `OverviewPage`: project hero, pipeline counters
  (characters/frames/approved shots/exports), one next action, current render,
  recent attempts, last export.
- Fallback route changed from `#/characters` to `#/overview`; `#/characters`
  explicitly parsed (fixes an R2 route regression found by e2e).
- Projects: cover collage from approved start frames, shot/approved counters,
  active-project glow, status labels; creation form preserved.
- Casting: portrait-led `CharacterCard` with 4:5 media, approved-reference ring,
  status, Bible version.
- Sidebar includes «Обзор»; breadcrumbs know the route.

## Not done yet
Character Detail still uses its existing panel stack; hero + tabs are deferred.
No API/DB changes.

## Verification
`npm test` 21 passed; build PASS; Stage 5 + 6F E2E 2/2.
Screenshots: `docs/REPORTS/ui-redesign/r2/`.
