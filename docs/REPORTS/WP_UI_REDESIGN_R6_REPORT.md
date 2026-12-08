# WP-UI-REDESIGN-R6 — Assembly

**Status:** partial — visual timeline + trim inputs added; drag handles and waveform not added.

## Delivered
- Approved clips appear as proportional timeline blocks; selected clips highlighted.
- First selected clip preview in a 9:16 player.
- Per-clip trim start/end number inputs are sent as existing
  `trim_start_s`/`trim_end_s` export fields.
- Project audio map: `api.projectTimeline` sections rendered as an energy-coloured
  strip (low/mid/high) with BPM; no browser audio decoding.
- FPS selector, audio upload, build action and export gallery retained; e2e passes.

## Not done
No drag-to-trim, no audio waveform, no playhead scrubbing. Existing API is reused;
no new export endpoint.

## Verification
Build PASS; Stage 5 + 6F E2E 2/2.
Screenshot: `docs/REPORTS/ui-redesign/r6/exports.png`.
