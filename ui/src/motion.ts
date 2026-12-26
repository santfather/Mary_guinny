/** DECISIONS §4.39: библиотека движений и сверка поз — типы API и чистая логика. */

export interface MotionClip {
  id: string;
  title: string;
  action: string;
  source: string;
  species: string;
  group: "human" | "animal" | "bird";
  /** Обычный размер зверя, м: холка, у птиц длина тела. У людей null. */
  size: number | null;
}

export interface MotionSource {
  id: string;
  title: string;
  url: string;
  license: string;
  attribution: string | null;
  species: string[];
  installed: boolean;
  reference_only: boolean;
  note: string | null;
}

export interface MotionLibrary {
  sources: MotionSource[];
  clips: MotionClip[];
}

export interface MotionMatch {
  species: string;
  group: "human" | "animal" | "bird";
  title: string;
  actions: string[];
  status: "found" | "no_action" | "no_clip" | "not_installed" | "no_source";
  message: string;
  clips: MotionClip[];
  sources: MotionSource[];
}

export interface PoseCheckResult {
  status: "close" | "differs" | "not_seen" | "no_reference" | "unsupported";
  message: string;
  detected_share: number | null;
  figures: {
    name: string;
    status: "close" | "differs" | "not_seen";
    seen_share: number;
    close_share: number;
    mean_error: number | null;
    worst_frames: number[];
  }[];
}

/** Готовые движения героев промта, по одному на героя, в порядке упоминания. */
export function suggestedClips(matches: MotionMatch[]): MotionClip[] {
  return matches.flatMap((item) => item.clips.slice(0, 1));
}

export const sizeLabel = (clip: MotionClip | undefined): string =>
  ({ human: "Рост, м", animal: "Высота в холке, м", bird: "Длина тела, м" })[clip?.group ?? "human"];

const percent = (share: number): string => `${Math.round(share * 100)}%`;

export function poseLines(result: PoseCheckResult): string[] {
  return result.figures.map((figure) => {
    const base = `${figure.name}: видно в ${percent(figure.seen_share)} кадров, суставы на месте ${percent(figure.close_share)}`;
    return figure.status === "differs" ? `${base}; хуже всего кадры ${figure.worst_frames.join(", ")}` : base;
  });
}
