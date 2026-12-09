# WP-UI-REDESIGN-R4 — Shot Workspace

**Status:** completed (functional workspace; desktop side-by-side stage rail is a visual refinement only).
**Branch:** `wp-ui-redesign-r2-r8`.

## Delivered

- `ShotWorkspaceNav` with real tab switching:
  **Промпт · Кадр · Рендер · Референсы · Дубли · Лаборатория β**.
- Persistent **stage**: approved take → latest take → start keyframe → empty state.
- Persistent **action bar** with `render-ready / не готов`, blockers and the single
  primary «Запустить рендер» action; selecting it opens the Render tab.
- **Takes strip** with poster/status/approved-star shortcuts.
- Active tab is reflected in `data-active-tab`; inactive inspector panels are
  removed from layout, not merely dimmed.
- «Лаборатория β» groups continuation, mouth preview, scene plan and compositions
  and is visibly marked EXPERIMENTAL.
- Shot-specific UI extracted to `ui/src/shot/ShotWorkspace.tsx`:
  `ShotWorkspaceNav`, `ShotStage`, `ShotTakesStrip`, `ShotTab`.
- Existing prompt/settings/keyframe/composition/attempt logic and API calls are
  unchanged.

## E2E update

Only navigation was updated:
- click «Промпт» before editing prompt revisions;
- click «Дубли» before reviewing attempts;
- duplicate status text disambiguated with `.first()` where the action bar and
  prompt badge both display readiness.
No assertions were weakened or removed.

## Verification

| Check | Result |
|---|---|
| `npm test` | 21 passed |
| `npm run build` | PASS |
| Playwright Stage 5 | PASS |
| Playwright Stage 6F | PASS |
| E2E total | 2 passed, 25.8 s |
| Backend/API/DB | unchanged |
| New npm dependencies | 0 |

Screenshots:
- `docs/REPORTS/ui-redesign/r4/shot.png` — Render + stage + action bar
- `docs/REPORTS/ui-redesign/r4/takes.png` — Takes tab
- `docs/REPORTS/ui-redesign/r4/lab.png` — Lab tab

## Remaining visual refinement

On ≥1440px the stage and inspector could be placed in two columns (stage left,
inspector right). The current workspace keeps the stage above the tabbed
inspector; all actions remain persistent and reachable. This is cosmetic, not a
missing function.
