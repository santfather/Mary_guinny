import type { ReferenceAsset } from "./api/types";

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
