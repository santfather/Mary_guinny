# WP-UI-REDESIGN-R1 — Application Shell

> Date: 2026-12-08. Branch: `wp-ui-redesign-r1`. Backend/API/DB untouched.

## Result

R1 shell is implemented on top of R0:

- left sidebar with production/library/tools groups and process order;
- always-visible project switcher with search popover and «Все проекты»;
- collapsible sidebar (`localStorage mary.sidebar`, 248px / 64px);
- breadcrumbs from project + current hash route;
- persistent Render Dock (worker online/offline/rendering, profile, thermal,
  available memory, swap, queue count; expandable details);
- toast provider and shared UI primitives: Button, IconButton, StatusPill, Modal,
  Icon set, Toast;
- `useRenderAgent()` poll every 5s, paused on hidden document;
- responsive overlay sidebar below 1024px.

Routes remain unchanged; R1 did not introduce `#/overview` (R2).

## Files

New:
- `ui/src/ui/{icons,Button,StatusPill,Modal,Toast}.tsx`
- `ui/src/shell/{Sidebar,Breadcrumbs,RenderDock,useRenderAgent}.tsx`
- `ui/src/styles/shell.css`

Modified:
- `ui/src/App.tsx` — shell composition, project switching, mobile sidebar
- `ui/src/styles/index.css` — imports shell layer

No `ui/src/api/*`, backend, worker or e2e changes.

## Verification

| Check | Result |
|---|---|
| `npm test` | 19 passed |
| `npm run build` | PASS |
| Playwright stage5 | PASS |
| Playwright stage6f | PASS |
| Browser E2E total | 2 passed |
| Desktop screenshot | 1440×900 |
| Mobile screenshot | 390×844 |

The first E2E attempt failed because a stale pending test job from the previous
run was claimed by the mock worker. It was cancelled through the existing API;
the clean rerun passed 2/2. No product defect was hidden by the rerun.

## Screenshots

`docs/REPORTS/ui-redesign/r1/`: projects, characters, shots, attempts, exports,
jobs, mobile-characters.

## Known limits / next

- Overview (`#/overview`) is R2.
- Projects/Characters/Shots still use their old page bodies; R2/R3 replace them.
- Shot workspace decomposition is R4.
- Render Dock shows current job id + queue count, not per-shot progress text yet;
  job progress remains on the shot page until R4.

## Next

R2 — Overview, Projects, Casting characters.
