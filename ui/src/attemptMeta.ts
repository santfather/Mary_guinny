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

export interface AttemptMetric {
  key: string;
  label: string;
  value: string;
  numeric: number | null;
  better: "lower" | "higher" | null;
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function firstNumber(values: Record<string, unknown> | null | undefined, keys: string[]): number | null {
  if (values == null) return null;
  for (const key of keys) {
    const value = numberValue(values[key]);
    if (value !== null) return value;
  }
  return null;
}

/** Structured metrics for the Attempts comparison table. */
export function attemptMetrics(attempt: Attempt): AttemptMetric[] {
  const values = attempt.render_parameters;
  const thermal = values?.thermal;
  const t = thermal !== null && typeof thermal === "object" && !Array.isArray(thermal)
    ? thermal as Record<string, unknown>
    : null;
  const duration = attempt.duration_s;
  const renderS = firstNumber(values, ["render_s", "elapsed_s", "render_seconds"]);
  const peak = firstNumber(t, ["peak_mem_mb", "peak_metal_mb"]);
  const min = firstNumber(t, ["min_available_mb"]);
  const swap = firstNumber(t, ["swap_used_mb_peak", "swap_peak_mb"]);
  const pressure = firstNumber(t, ["max_pressure_level"]);
  const width = firstNumber(values, ["width"]);
  const height = firstNumber(values, ["height"]);
  const frames = firstNumber(values, ["num_frames"]);
  const fps = firstNumber(values, ["frame_rate", "fps"]);
  const preset = values?.preset;
  return [
    { key: "duration", label: "Длительность", value: duration === null ? "—" : `${duration.toFixed(2)} с`, numeric: duration, better: null },
    { key: "render", label: "Время рендера", value: renderS === null ? "—" : `${renderS.toFixed(0)} с`, numeric: renderS, better: "lower" },
    { key: "peak", label: "Пик памяти", value: peak === null ? "—" : `${Math.round(peak)} MB`, numeric: peak, better: "lower" },
    { key: "min", label: "Мин. свободно", value: min === null ? "—" : `${Math.round(min)} MB`, numeric: min, better: "higher" },
    { key: "swap", label: "Swap пик", value: swap === null ? "—" : `${Math.round(swap)} MB`, numeric: swap, better: "lower" },
    { key: "pressure", label: "Давление", value: pressure === null ? "—" : String(pressure), numeric: pressure, better: "lower" },
    { key: "preset", label: "Пресет", value: typeof preset === "string" ? preset : "—", numeric: null, better: null },
    { key: "resolution", label: "Разрешение", value: width !== null && height !== null ? `${Math.round(width)}×${Math.round(height)}` : "—", numeric: null, better: null },
    { key: "frames", label: "Кадры", value: frames === null ? "—" : String(Math.round(frames)), numeric: null, better: null },
    { key: "fps", label: "FPS", value: fps === null ? "—" : String(fps), numeric: null, better: null },
    { key: "seed", label: "Seed", value: attempt.seed === null ? "—" : String(attempt.seed), numeric: null, better: null },
    { key: "face", label: "Похожесть лица", value: "—", numeric: null, better: "higher" },
  ];
}
