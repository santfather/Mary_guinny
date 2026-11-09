import type { Attempt } from "./api/types";

// Порядок ключей `render_parameters`, которые пишет воркер (WP-N3).
export const PARAMETER_KEYS = [
  "width",
  "height",
  "num_frames",
  "frame_rate",
  "fps",
  "cfg_scale",
  "aspect_ratio",
  "long_side",
  "shot_key",
  // WPC-03: провенанс продолжения и фактическая ревизия промпта.
  "origin_shot_id",
  "target_shot_id",
  "prompt_revision_id",
  "prompt_revision_version",
  "prompt_sha256",
  // STAGE 2: snapshot/legacy provenance и thermal/memory peaks.
  "provenance",
  "preset",
  "preset_source",
  "recovered",
];

// WP-THERMAL-03 (T-07): preview-попытка — не финальный ролик.
export function isPreviewAttempt(attempt: Attempt): boolean {
  return attempt.render_parameters?.preview === true;
}

export function attemptMeta(attempt: Attempt): { summary: string[]; parameters: string[] } {
  const summary: string[] = [];
  if (isPreviewAttempt(attempt)) summary.push("preview");
  if (attempt.seed !== null) summary.push(`seed ${attempt.seed}`);
  if (attempt.duration_s !== null) summary.push(`${attempt.duration_s.toFixed(2)} с`);
  if (attempt.workflow_version !== null) {
    summary.push(`wf ${attempt.workflow_version.slice(0, 8)}`);
  }
  if (attempt.model_hash !== null) summary.push(`model ${attempt.model_hash.slice(0, 8)}`);
  const values = attempt.render_parameters;
  const thermal = values?.thermal;
  if (thermal !== null && typeof thermal === "object" && !Array.isArray(thermal)) {
    const data = thermal as Record<string, unknown>;
    if (typeof data.min_available_mb === "number") {
      summary.push(`mem min ${data.min_available_mb} MB`);
    }
    if (typeof data.peak_mem_mb === "number") {
      summary.push(`peak ${data.peak_mem_mb} MB`);
    }
    if (typeof data.max_pressure_level === "number") {
      summary.push(`pressure ${data.max_pressure_level}`);
    }
    if (typeof data.swap_used_mb_peak === "number") {
      summary.push(`swap ${data.swap_used_mb_peak} MB`);
    }
  }
  const parameters =
    values === null
      ? []
      : PARAMETER_KEYS.filter((key) => values[key] !== undefined).map(
          (key) => `${key}=${String(values[key])}`,
        );
  return { summary, parameters };
}
