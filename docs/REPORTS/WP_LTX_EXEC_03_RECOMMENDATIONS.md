# WP-LTX-EXEC-03 — RECOMMENDATIONS

## Conclusion

**Keep ComfyUI as the production executor.** Controlled paired measurements show no
material ComfyUI overhead:

- 49f: ComfyUI **231.3 s** vs direct MLX **238.0 s**.
- 97f: ComfyUI **425.7 s** vs direct MLX **424.3 s**.

The historical 602.4 s ComfyUI result was produced under severe memory pressure
(minimum available 1.23 GB, swap peak 10.74 GB), not by a 190 s execution-graph
overhead. Do **not** add a native MLX backend for a gain that is not reproducible.

## Recommended mode

- **SAFE distilled 8+3, low_ram=true, 576×1024, 97f, seed 42** remains the only
  quality-preserving mode. Current ComfyUI time is **425.7 s**.
- The historical **411.8 s** direct figure is close (about 3% difference) and is
  not evidence of a ComfyUI defect.
- FAST 8+2 (330.2 s) has last-frame facial distortion; **NO-GO**.
- FP16 (577.7 s) is a regression; **NO-GO**.
- 6+3, 5+x and two-stage/TeaCache remain unvalidated or rejected.
- No production default switch.

## Stability

- A second sequential ComfyUI SAFE 49f job completed in **230.7 s** after a 97f
  job; first 49f was **231.3 s**.
- The second job reused cached nodes 1/2, did not show RSS/Metal growth in the
  available counters, and had lower swap peak (6.17 GB vs 7.24 GB).
- Only two sequential jobs were run; three-job endurance and worker-queue
  execution remain **NOT TESTED**.

## Operational guidance

1. Keep SAFE explicit; use `MARY_LTX_DEFAULT_PROFILE=safe` only after sign-off.
2. Start a job only when system memory is in a safe state; the same binary can
   vary from ~425 s to >600 s based on swap/pressure.
3. Do not use the historical 602.4 s as a backend benchmark; label it
   memory-pressure historical.
4. Native MLX remains a research option only; no integration justified.
5. Re-run the controlled pair after a macOS restart to check reproducibility.
6. Human quality approval is still required; SAFE is PASS visual, not production
   approved.

## Target

The desirable **<350 s** target is **NOT MET** while preserving SAFE quality.
FAST reaches 330.2 s only with a quality failure. Do not trade quality for KPI.
