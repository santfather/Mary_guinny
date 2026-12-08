# WP-UI-REDESIGN-R0 — Design Foundation & Repaint

> **Date:** 2026-12-08. **Branch:** `wp-ui-redesign-r0` (from
> `claude/project-thread-3mdcct`, HEAD `38579cc` per brief).
> **Scope:** R0 only. R1–R8 are not started.
> **No API, DB, migrations, worker, backend, routes or navigation were changed.**

## 1. Result

R0 is implemented with the **no-new-dependency fallback**:

- new token system: night-stage palette, spacing, radii, elevation, type and motion;
- local font stack fallback (`Avenir Next`/`Manrope`/`JetBrains Mono` → system),
  no CDN and no `@fontsource` packages;
- base/typography/motion layers and a compatibility repaint layer over the old
  `styles.css`;
- every hardcoded colour in `styles.css` replaced by a token reference;
- `prefers-reduced-motion` and visible keyboard focus;
- top bar and cards repainted; existing classes and e2e contracts preserved.

Deliberate R0 boundary: **no sidebar, no new Overview, no route changes, no
Shot workspace decomposition yet.** Those are R1/R2/R4.

## 2. Files

| File | Action |
|---|---|
| `ui/src/styles/tokens.css` | new — palette/spacing/type/motion/elevation |
| `ui/src/styles/base.css` | new — body, focus, scrollbars |
| `ui/src/styles/typography.css` | new — display/UI/mono roles |
| `ui/src/styles/motion.css` | new — page/card fade, scan, reduced-motion |
| `ui/src/styles/redesign.css` | new — R0 repaint of existing classes |
| `ui/src/styles/index.css` | new — import order: tokens → legacy → layers |
| `ui/src/styles.css` | tokenized; 41 colour literals replaced; root mapped to tokens |
| `ui/src/main.tsx` | imports `styles/index.css` |
| `ui/src/App.tsx` | brand tag «библиотека» → «студия» |

No `backend/`, `worker/`, `ui/src/api/*`, route or test-contract changes.

## 3. Tokens and contrast

Palette follows the brief’s «закатный неон». One deliberate adjustment:
`--c-text-3` is **#8c8996** instead of #6f6d7a, because #6f6d7a gives only
**3.41–3.68:1** on `--c-surface-2`/`--c-surface-1`. The adjusted value gives
**5.05:1** and is used for captions; `--c-text-2` is 7.3:1, `--c-text` 15.2:1,
primary ink on accent 6.69:1.

`--c-muted` was aligned to the same accessible value. This is a documented
deviation from the draft palette for accessibility.

## 4. Verification

| Check | Result |
|---|---|
| `cd ui && npm test` | **19 passed** |
| `cd ui && npm run build` | **PASS** (tsc + vite; 25.28 kB CSS) |
| Playwright `stage5` | **PASS** |
| Playwright `stage6f` | **PASS** |
| Browser E2E total | **2 passed** (27.0 s) |
| Hardcoded colours in `styles.css` / `base` / `typography` / `motion` / `redesign` | **0** |
| Backend tests | not run; no backend change |
| `git diff --stat -- ui` | 3 modified + new `styles/` + report/screenshots |

E2E ran against isolated backend `127.0.0.1:8001` + Vite `5174`, test DB and
`/tmp` storage; services were stopped afterwards.

## 5. Screenshots

Directory: `docs/REPORTS/ui-redesign/r0/`

- after: `projects.png`, `characters.png`, `shots.png`, `attempts.png`,
  `exports.png`, `jobs.png` (1440×900, real E2E project data);
- before: `before-*.png` — reconstructed by applying the pre-R0 `styles.css`
  to the same current DOM, not a separate old-build server. This is an
  approximation for visual comparison; the functional before/after is the
  CSS diff.

## 6. What changed visually

- amber filled pills → graphite tabs with a magenta left tally bar;
- flat cards → layered graphite surfaces with a 2px hover lift and stronger border;
- inputs/selects/textarea → surface-3 fields with violet focus ring;
- buttons → sunset-gradient primary with dark ink; ghost/secondary retains border;
- statuses → tally colours (ok/warn/danger/info/muted) with semantic tinted chips;
- display type → Avenir Next/system display stack; mono data → tabular mono stack;
- page entrance/card hover → 200/120 ms transform/opacity only;
- top bar allowed to wrap and, below 1200px, scroll horizontally rather than break;
- content width 1180px → 1440px on working screens.

## 7. Known limitations / next

- The old `styles.css` is still the legacy base (R0 explicitly does not delete it);
  R8 should remove or reduce it to <300 lines.
- No sidebar/Render Dock/Overview yet — those require R1/R2 and route changes.
- `before-*` screenshots are reconstructed, not a preserved old server build.
- No new fonts/icons: dependency approval (§12 of the plan) was not assumed.
- No commit/push/merge; reviewer should approve R0 before R1.

## 8. Next WP

**R1 — shell:** sidebar, always-visible project switcher, breadcrumbs, Render Dock,
toasts, `ui/src/ui/` primitives, `#/overview` fallback (requires the route decision).
Do not start R1 until R0 is accepted.
