import type { Attempt, ReferenceAsset } from "./api/types";

/** DECISIONS §4.35: правила выбора референсов для кадра FLUX.2 klein. */

export const MAX_REF_KEYFRAME_REFERENCES = 5;

export function usableForRefKeyframe(
  asset: Pick<ReferenceAsset, "mime_type" | "status">,
): boolean {
  return (
    (asset.mime_type === null || asset.mime_type.startsWith("image/")) &&
    (asset.status === "draft" || asset.status === "approved")
  );
}

/** Порядок выбора = номер «image N» в описании; больше пяти не добавляется. */
export function toggleSelection(selected: string[], id: string): string[] {
  if (selected.includes(id)) return selected.filter((value) => value !== id);
  if (selected.length >= MAX_REF_KEYFRAME_REFERENCES) return selected;
  return [...selected, id];
}

/** §4.38: конечный кадр — keyframe-попытка с ролью end (якорь рендера, не стартовый кадр). */
export function isEndKeyframe(attempt: Pick<Attempt, "kind" | "render_parameters">): boolean {
  return attempt.kind === "keyframe" && attempt.render_parameters?.keyframe_role === "end";
}

/** Готовые конечные кадры шота, свежие первыми: первый — якорь рендера по умолчанию. */
export function endKeyframes<T extends Pick<Attempt, "kind" | "status" | "created_at" | "render_parameters">>(
  attempts: T[],
): T[] {
  return attempts
    .filter((attempt) => isEndKeyframe(attempt) && attempt.status === "completed")
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

/** Размер видео стартового кадра (если он собран по референсам): конечный кадр — того же размера. */
export function startVideoSize(
  attempts: Pick<Attempt, "id" | "render_parameters">[],
  startAttemptId: string | null,
): { width: number; height: number } | null {
  const start = attempts.find((attempt) => attempt.id === startAttemptId);
  const width = start?.render_parameters?.video_width;
  const height = start?.render_parameters?.video_height;
  return typeof width === "number" && typeof height === "number" ? { width, height } : null;
}
