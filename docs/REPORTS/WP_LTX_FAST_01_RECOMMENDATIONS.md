# WP-LTX-FAST-01 — RECOMMENDATIONS

## Measured candidates (97 frames, 576×1024, 24 fps, seed 42)

| Candidate | Time | Quality |
|---|---:|---|
| `safe` distilled 8+3, low_ram=true, updated MLX/ComfyUI | **411.8 s** | **stable; recommended** |
| `fast` distilled 8+2, low_ram=true, updated MLX/ComfyUI | **330.2 s** | last-frame facial distortion; **not approved** |
| old `safe` low_ram=true, MLX 0.32.4 | 563.0 s | stable |
| old `fast` 8+2, MLX 0.32.4 | 402.2 s | last-frame distortion |
| original 97f `low_ram=false` | **BLOCKED** | not measured |

## Recommendation

1. **SAFE / production candidate:** `distilled 8+3`, `low_ram=true`, updated
   ComfyUI 0.47.0 + MLX 0.32.5. This preserves the tested visual baseline and is
   the only configuration recommended for further production validation.
2. **FAST:** `distilled 8+2`, `low_ram=true` is ~1.25× faster than SAFE and
   ~1.70× faster than the old MLX SAFE 97f result, but it changes the last-frame
   face/anatomy. Do not enable it without human visual approval.
3. **Do not use** 5+2 or 5+3 at 97f: contact sheets show head/pose drift.
4. **QUALITY:** two-stage 30+3 was not completed; leave `quality` NOT VALIDATED
   and do not expose it as production quality.
5. **EXPERIMENTAL:** FP16/TeaCache are wired but not GPU-validated; require
   `LTX2_COMPUTE_DTYPE=float16` in the ComfyUI process and separate approval.

## Deployment

- Default remains `baseline`; no automatic switch.
- Runtime custom-node patch and workflow template must be deployed together.
- Production DB/migration is unaffected.
- First deployment should run one approved shot through SAFE at 97f, record
  memory/swap/quality, then require human sign-off before enabling FAST.
