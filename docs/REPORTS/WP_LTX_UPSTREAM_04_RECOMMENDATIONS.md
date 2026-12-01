# WP-LTX-UPSTREAM-04 — RECOMMENDATIONS

## Result

**No upstream flag tested here is retained.** The SAFE baseline remains the best
verified configuration. The target <350 s is **NOT MET**.

The upstream runtime already has the relevant safe optimizations active:

- AdaLN dedupe and lazy per-block gather (`LTX2_ADALN_DEDUPE=1`,
  `LTX2_ADALN_LAZY=1`).
- DiT eval every 8 blocks (`LTX2_DIT_EVAL_EVERY=8`), Gemma eval every layer
  (`LTX2_GEMMA_EVAL_EVERY=1`).
- Compiled streaming block forward and per-block sync under `low_ram=true`.
- Automatic VAE tiling from `LTX2_VAE_DECODE_BUDGET_GB` (default half unified
  memory), streamed frame output.
- No unnecessary MP4 re-encode; output is streamed through ffmpeg.

## Do not enable

- `LTX2_DIT_EVAL_EVERY=16`: no speed gain; keep 8 for watchdog margin.
- `LTX2_ADALN_DEDUPE=0` / `LTX2_ADALN_LAZY=0`: no gain; defaults are better.
- `LTX2_VAE_DECODE_KEEP_CACHE=1`: no gain, higher RSS.
- `LTX2_VAE_DECODE_BUDGET_GB=12`: ~1% time, not worth output change and higher
  peak memory.
- `LTX2_SOL_TAU`: no measurable effect at 49f/576×1024 in this run; output was
  byte-identical, so it is not a useful optimization here.
- FP16 remains rejected from MEM-02; FAST 8+2 remains quality-rejected.

## What to do instead

1. Keep `SAFE distilled 8+3`, `low_ram=true`; ComfyUI is equivalent to direct MLX
   in controlled tests.
2. Keep defaults `DIT_EVAL_EVERY=8`, AdaLN dedupe/lazy on, VAE keep-cache off.
3. Do not trade quality for the 350 s target.
4. Revisit TeaCache/two-stage only with a memory-safe plan and visual approval;
   they were not tested here.
5. For further gains, profile inside the three stage-2 forwards with a dedicated
   MLX profiler; no upstream switch exposed in 0.18.0 produced a verified gain.

## Runtime stability

Controlled EXEC-03 data still applies: direct 97f **424.3 s**, ComfyUI 97f
**425.7 s**, sequential second 49f **230.7 s**. The old 602.4 s ComfyUI number is
a memory-pressure historical result, not a backend overhead.
