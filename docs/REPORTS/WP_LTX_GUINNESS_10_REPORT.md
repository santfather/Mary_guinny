# WP-LTX-GUINNESS-10 — GUINNESS MORNING WORKOUT

> **Date:** 2026-12-01. **Branch:** `feature/wp-ltx-production-08`.
> **Hardware:** MacBook Pro M3 Pro, 18 GiB, macOS 27.2.1.
> **Result:** 10 clips and a 40.44 s final MP4 produced through the real ComfyUI/LTX-2.3 MLX path.

## 1. Reference verification

- Reference: `docs/cats/Guiness_1_clean.png`.
- Format: **PNG, 231×191, RGBA**, 68 KB.
- SHA-256: **`55c95f5f91486fd0b7946c414dacd98ce2d38726a84de5305bf825aedc99cdd7`**.
- The reference was opened and visually inspected: **brown sable Burmese**, short glossy
  chocolate-brown coat, darker chocolate face mask/ears/paws, large amber-yellow eyes,
  broad rounded head, compact muscular body, natural feline anatomy.
- Start frames were composited from this reference only; no other cat image was used.
  The cat cutout was not redrawn. A seated start frame for SHOT 08 was derived from a
  generated take of the same cat (documented in `prompts/shots.json` and `manifest.json`).
- Reference manifest: `runtime/productions/guinness_morning_workout_01/reference/reference_manifest.json`.

## 2. Pipeline configuration

| Parameter | Value |
|---|---|
| Backend | ComfyUI 0.47.0, `LTX2MLXModelLoader` + `LTX2MLXGenerate` |
| Model | `dgrauet/ltx-2.3-mlx-q4`, LTX-2.3 q4 int4/g64 |
| Compute | **BF16 internals**; ComfyUI started with `LTX2_COMPUTE_DTYPE=bfloat16` |
| Pipeline | distilled, 8 stage-1 + 3 stage-2 steps |
| Memory | `low_ram=true`; one serial GPU job at a time |
| Resolution | 576×1024 |
| Frames / FPS | 97 / 24 |
| Seed | distinct per shot (see table) |
| Audio | native LTX audio stream + external British TTS |
| Camera | static, single continuous shot per clip |

No production default was changed; no migration or parallel GPU job was used.

## 3. Ten-shot production manifest

Prompts and complete metadata: `prompts/shots.json`; production manifest:
`manifest.json`; reference start frames:
`reference/start_full_576x1024.png`, `reference/start_close_576x1024.png`,
`reference/start_seated_576x1024.png`.

| Shot | Action | Seed | Render time | Motion | Identity | Audio | Status |
|---|---|---:|---:|---|---|---|---|
| 01 | The Awakening — head lift, blink | 3001 | 355.5 s | PASS | PASS | external TTS + native | USED |
| 02 | First Stretch — front paws/chest | 1002 | 355.6 s | PARTIAL | PASS | external TTS + native | USED |
| 03 | Getting Up — front then rear legs | 3003 | 360.5 s | PASS | PASS | external TTS + native | USED |
| 04 | Back Stretch — stand/arch | 1004 | 355.6 s | PARTIAL | PASS | external TTS + native | USED |
| 05 | Big Yawn — mouth/tongue/teeth | 3005 | 355.7 s | PASS | PASS | external TTS + native | USED |
| 06 | Shoulder Work — steps/weight shift | 1006 | 355.8 s | PARTIAL | PASS | external TTS + native | USED |
| 07 | The Hop — small jump/landing | 1007 | 355.5 s | PASS | PASS | external TTS + native | USED, bottom foreground blur |
| 08 | Recovery — seated/breathing | 3008 | 355.8 s | PARTIAL | PASS | external TTS + native | USED |
| 09 | Final Effort — paw extension/retract | 1009 | 355.5 s | PARTIAL | PASS | external TTS + native | USED, first-pass take |
| 10 | Workout Complete — lie/head down/eyes | 1010 | 355.6 s | PASS | PASS | external TTS + native | USED |

Successful-take render sum: **3561.1 s ≈ 59.4 min**. Additional pilot/retry renders
were required (see §10); total GPU wall time was longer.

## 4. Generation times and memory

All ten successful takes are 97 frames, 24 fps, 576×1024, H.264 + AAC 48 kHz stereo.
Individual successful takes: **350.5–360.5 s** (median ~355.6 s). Render logs:
`runtime/productions/guinness_morning_workout_01/logs/shot_01.json` … `shot_10.json`.

For successful takes:

- minimum available memory observed per shot: ~**2.33–2.73 GiB**;
- swap peak per shot: ~**3.25–4.20 GiB**;
- no parallel GPU jobs;
- all jobs completed; no forced kill, no system metal-limit changes.

## 5. Audio generation method

### Native LTX

Every generated MP4 contains a native LTX AAC 48 kHz stereo audio stream. It was
retained at **0.30 volume** as ambience/breathing texture. It did **not** provide
reliable intelligible English dialogue on its own; the native stream is not being
presented as the spoken performance.

### External TTS

Dialogue was synthesized locally with macOS **`say -v Daniel`** (English UK,
British male, rate 155), converted to 48 kHz stereo WAV, delayed 350 ms, and mixed
over the native stream at 1.35 gain. The exact lines are in `prompts/shots.json`
and under `audio/shot_XX_voice.wav`.

**Provenance:** native LTX = ambience only; spoken lines = external macOS TTS;
mixing/assembly = FFmpeg. No cloud TTS, no music, no titles.

## 6. Identity consistency

- All ten shots use the **same brown sable Burmese reference**.
- Identity features retained: dark chocolate face mask, amber-yellow eyes, rounded
  head, short brown coat, dark ears/paws, natural feline body.
- No clothes, human hands, extra paws, or anthropomorphic body were intentionally
  generated. SHOT 08 was regenerated from a seated start after a bipedal first take.
- Background/room and coat lightness vary between takes; this is visible and is
  recorded as a limitation, not claimed as perfect continuity.
- The reference was never replaced by the previous cream benchmark cat.

## 7. Motion quality

| Shot | Assessment |
|---|---|
| 01 | Head lift and sleepy blink visible; small motion. |
| 02 | Front-paw/chest stretch visible, but the full spine arch is not clear. |
| 03 | Rises from lying to standing on four paws. |
| 04 | Standing/weight shift is clear; the back arch is subtle. |
| 05 | Clear wide feline yawn with tongue; strongest motion take. |
| 06 | Walking/shoulder movement is partial; not a clean multi-step walk. |
| 07 | Small hop onto cushion and landing; good action. |
| 08 | Seated/breathing then moves off; four-paw, no bipedal final take. |
| 09 | Seated paw extension/retraction; background is a framed first-pass take. |
| 10 | Lies down, tucks head, closes eyes; good closing action. |

No shot is claimed as production-perfect. SHOT 04/06/08/09 are marked PARTIAL.

## 8. Audio quality

- Final audio: AAC 48 kHz stereo; after loudness normalization max **−1.5 dB**, mean **−24.1 dB**.
- Each clip has a voice line; no clip is silent.
- Native LTX audio is quiet; the external voice is the intelligible dialogue.
- Exact voice lines match the brief. Subjective British accent/quality requires the
  user to listen; no claim of studio-grade voice acting.
- No music, no extra titles.

## 9. Failed and retried shots

| Issue | Resolution |
|---|---|
| SHOT 02 pilot had burned-in subtitle | Regenerated once without dialogue in video prompt |
| SHOT 01 had burned-in subtitle | Regenerated with clean prompt/new seed |
| SHOT 03 had garbled subtitle | Regenerated with clean prompt/new seed |
| SHOT 05 first take had no clear yawn | Retried full-context; clear yawn achieved |
| SHOT 07 retry produced a duplicated body | Reverted to the good jump take; bottom overlay blurred |
| SHOT 08 first retry still bipedal | Regenerated from seated start; final four-paw take |
| SHOT 09 retries produced captions/box | Reverted to clean first-pass seated take with soft backdrop |
| SHOT 09 later retry had large captions | Rejected; not used |

The rejected takes are preserved under `clips/rejected/`; no old user video was
deleted.

## 10. Final assembly

- Ten mixed clips: `clips/shot_01_mixed.mp4` … `shot_10_mixed.mp4`.
- Final: **`final/GUINNESS_MORNING_WORKOUT_40S.mp4`**.
- Contact sheet: `review/contact_sheet.png`.
- Assembly: FFmpeg concat of ten normalized 4.041667 s clips; H.264 video copy,
  AAC audio; no music/titles.

## 11. Final file validation

FFprobe of the final file:

| Property | Value |
|---|---|
| Container | MP4 |
| Video | H.264, **576×1024**, **24 fps**, **970 frames** |
| Audio | AAC, 48 kHz, stereo, 1889 frames |
| Duration | **40.437 s** |
| Size | ~7.47 MB |
| Corruption | none detected by ffprobe/ffmpeg |

## 12. Limitations

- Background/room and coat tone are not perfectly consistent across ten independent
  takes; identity is recognizable but continuity is not seamless.
- SHOT 02/04/06/08/09 are partial motions; SHOT 07 uses a bottom foreground blur to
  remove a model-generated caption while preserving the jump.
- SHOT 09 retains a soft rectangular backdrop from the first-pass take.
- Native LTX dialogue was not reliable; spoken lines are macOS Daniel TTS.
- Only one approved reference exists; no multi-reference identity conditioning was
  used.
- No human quality approval is claimed; the final is for user review.
- No worker-queue E2E, production DB write, migration, default change, or push/merge.

## 13. Recommendations

1. Review the final video and either accept it as a production test or select
   individual shots for regeneration.
2. For future runs, add a **seated/standing start-frame library** per action to avoid
   lying-to-standing ambiguity and bipedal failures.
3. Keep dialogue **out of video prompts**; use TTS separately. Video prompts with
   quoted speech produced burned-in/garbled captions.
4. Preserve native LTX audio at low level only if it adds ambience; do not claim it
   as intelligible dialogue.
5. A 10-shot run at ~356 s/shot costs ~59 min of successful GPU time; retries can
   add 50%+ and must be budgeted.
6. If continuity is critical, use a proper multi-image/keyframe conditioning path;
   the current one-image I2V + original reference is recognizable but not seamless.

## 14. Final artifacts

- Final: `runtime/productions/guinness_morning_workout_01/final/GUINNESS_MORNING_WORKOUT_40S.mp4`
- Clips: `runtime/productions/guinness_morning_workout_01/clips/shot_01.mp4` … `shot_10.mp4`
- Mixed clips: `clips/shot_01_mixed.mp4` … `shot_10_mixed.mp4`
- Audio: `audio/shot_01_voice.wav` … `shot_10_voice.wav`
- Contact: `review/contact_sheet.png`
- Manifest: `manifest.json`
- Prompts: `prompts/shots.json`
- Reference: `reference/reference_manifest.json`
- Logs: `logs/`
