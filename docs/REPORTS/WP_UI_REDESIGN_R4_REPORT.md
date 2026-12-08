# WP-UI-REDESIGN-R4 — Shot workspace

**Status:** partial — workspace navigation/filmstrip added, full inspector split not complete.

## Delivered
- Sticky shot workspace nav: current-scene filmstrip + section buttons
  (Промпт, Стартовый кадр, Рендер, Лаборатория β, Дубли).
- Sections have stable anchors; «Лаборатория β» is visibly marked EXPERIMENTAL.
- Existing render/prompt/frame/attempts logic unchanged; e2e contracts preserved.
- Bottom takes strip: poster/status/approved-star shortcuts for the shot’s attempts,
  without duplicating approve/reject controls.

## Not done
The 11 panels are not yet split into Prompt / Render / Lab / Takes components;
the nav scrolls rather than switching tab content.

## Verification
Build PASS; Stage 5 + 6F E2E 2/2.
Screenshot: `docs/REPORTS/ui-redesign/r4/shot.png`.
