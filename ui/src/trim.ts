export interface TrimRange {
  start: number;
  end: number;
}

export function frameDuration(fpsPolicy: "24" | "30" | "source", sourceFps = 24): number {
  return 1 / (fpsPolicy === "source" ? sourceFps : Number(fpsPolicy));
}

/** Returns a human-readable error, or null when the trim is valid. */
export function validateTrim(start: number, end: number, duration: number | null, fps: number): string | null {
  if (!Number.isFinite(start) || !Number.isFinite(end)) return "start/end должны быть числами";
  if (start < 0) return "начало не может быть меньше 0";
  if (duration !== null && end > duration + 1e-6) return "конец больше длительности клипа";
  if (end <= start) return "конец должен быть больше начала";
  if (end - start < 0.1) return "минимум 0.1 с";
  if (end - start < fps - 1e-6) return "минимум один кадр";
  return null;
}
