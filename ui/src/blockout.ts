/** DECISIONS §4.37: черновик шота в Blender — модель редактора и перевод в сцену API. */

import type { MotionClip } from "./motion";

export type Vec3 = [number, number, number];
export type BlockoutKind = "figure" | "box" | "cylinder" | "sphere";
export type BlockoutPose = "stand" | "sit" | "reach" | "arms_up" | "zombie";
export type Moment = "start" | "end";

/** §4.39: готовое движение из библиотеки; `clip` — id из каталога. */
export interface LibraryMotion {
  clip: string;
  speed: number;
}

export interface BlockoutScene {
  width: number;
  height: number;
  room: { width: number; depth: number; height: number } | null;
  objects: {
    name: string;
    kind: BlockoutKind;
    shade: number;
    height: number;
    pose: BlockoutPose;
    size: Vec3;
    // Задаются агентом через API; простой редактор их не правит (берёт первый и последний ключ).
    color?: Vec3 | null;
    build?: "average" | "stocky" | "slim" | "female";
    gait?: "none" | "walk" | "shuffle";
    attach?: { to: string; joint: string; from_t: number } | null;
    motion?: LibraryMotion | null;
    keys: { t: number; position: Vec3; turn: number; tilt?: number; limbs?: Record<string, number> | null }[];
  }[];
  camera: { keys: { t: number; position: Vec3; look_at: Vec3; lens: number }[] };
  light: { position: Vec3; power: number; ambient: number };
}

export interface Blockout {
  attempt_id: string;
  created_at: string;
  scene: BlockoutScene | null;
  edited_in_blender: boolean;
  width: number;
  height: number;
  frames: number;
  fps: number;
  gray_content_url: string;
  depth_content_url: string;
  frame_reference_id: string;
}

export interface BlockoutList {
  blender_available: boolean;
  items: Blockout[];
}

export interface Placement {
  position: Vec3;
  turn: number;
}

export interface DraftObject {
  name: string;
  kind: BlockoutKind;
  pose: BlockoutPose;
  shade: number;
  height: number;
  size: Vec3;
  gait?: "none" | "walk" | "shuffle";
  motion?: LibraryMotion | null;
  start: Placement;
  end: Placement;
}

export interface CameraView {
  position: Vec3;
  look_at: Vec3;
  lens: number;
}

export interface Draft {
  portrait: boolean;
  room: BlockoutScene["room"];
  objects: DraftObject[];
  camera: { start: CameraView; end: CameraView };
  light: BlockoutScene["light"];
}

const still = (position: Vec3, turn = 0): { start: Placement; end: Placement } => ({
  start: { position, turn },
  end: { position, turn },
});

export function defaultDraft(): Draft {
  const view: CameraView = { position: [0, -4.4, 1.5], look_at: [0, 0.5, 1.15], lens: 32 };
  return {
    portrait: false,
    room: { width: 6, depth: 6, height: 2.9 },
    objects: [
      { name: "герой 1", kind: "figure", pose: "stand", shade: 0.75, height: 1.8, size: [1, 1, 1], ...still([-1, 0.4, 0], 25) },
      { name: "герой 2", kind: "figure", pose: "stand", shade: 0.85, height: 1.68, size: [1, 1, 1], ...still([1, 0.4, 0], -25) },
    ],
    camera: { start: view, end: view },
    light: { position: [-2.5, -2, 2.7], power: 250, ambient: 0.5 },
  };
}

export function newObject(kind: BlockoutKind, index: number): DraftObject {
  return {
    name: kind === "figure" ? `герой ${index}` : `предмет ${index}`,
    kind,
    pose: "stand",
    shade: kind === "figure" ? 0.8 : 0.4,
    height: 1.75,
    size: [1, 0.6, 0.76],
    ...still([0, 0.8, 0]),
  };
}

const FLY_HEIGHT = 1.5;
/** id без имени движения: чья это фигура. */
const model = (clip: string | undefined): string => clip?.slice(0, clip.lastIndexOf("/")) ?? "";

/** Движение из библиотеки вместо встроенной походки; null возвращает позу. Новый зверь получает свой размер, птица — высоту. */
export function withMotion(object: DraftObject, clip: MotionClip | null): DraftObject {
  const next: DraftObject = clip === null
    ? { ...object, motion: null }
    : { ...object, gait: "none", motion: { clip: clip.id, speed: 1 } };
  if (model(object.motion?.clip) === model(clip?.id)) return next;
  const lift = (place: Placement): Placement => {
    const [x, y, z] = place.position;
    const height = clip?.group === "bird" ? (z === 0 ? FLY_HEIGHT : z) : (z === FLY_HEIGHT ? 0 : z);
    return { ...place, position: [x, y, height] };
  };
  return {
    ...next,
    height: clip?.size ?? (object.height < 1 ? 1.75 : object.height),
    start: lift(object.start),
    end: lift(object.end),
  };
}

const same = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);

export function toScene(draft: Draft): BlockoutScene {
  return {
    width: draft.portrait ? 448 : 832,
    height: draft.portrait ? 832 : 448,
    room: draft.room,
    objects: draft.objects.map(({ start, end, ...object }) => ({
      ...object,
      keys: same(start, end) ? [{ t: 0, ...start }] : [{ t: 0, ...start }, { t: 1, ...end }],
    })),
    camera: {
      keys: same(draft.camera.start, draft.camera.end)
        ? [{ t: 0, ...draft.camera.start }]
        : [{ t: 0, ...draft.camera.start }, { t: 1, ...draft.camera.end }],
    },
    light: draft.light,
  };
}

const view = ({ position, look_at, lens }: CameraView): CameraView => ({ position, look_at, lens });
const placement = ({ position, turn }: Placement): Placement => ({ position, turn });

/** Редактор знает только начало и конец: промежуточные ключи из API он не сохранит. */
export function fromScene(scene: BlockoutScene): Draft {
  return {
    portrait: scene.height > scene.width,
    room: scene.room,
    objects: scene.objects.map(({ keys, ...object }) => ({
      ...object,
      start: placement(keys[0]!),
      end: placement(keys[keys.length - 1]!),
    })),
    camera: {
      start: view(scene.camera.keys[0]!),
      end: view(scene.camera.keys[scene.camera.keys.length - 1]!),
    },
    light: scene.light,
  };
}

export type CameraMove = "static" | "push" | "pull" | "left" | "right" | "orbit";

export const CAMERA_MOVES: { id: CameraMove; label: string }[] = [
  { id: "static", label: "Стоит" },
  { id: "push", label: "Наезд" },
  { id: "pull", label: "Отъезд" },
  { id: "left", label: "Проезд влево" },
  { id: "right", label: "Проезд вправо" },
  { id: "orbit", label: "Облёт" },
];

const round = (value: number): number => Math.round(value * 100) / 100;

/** Конечная точка камеры для типового движения; начальная не меняется. */
export function cameraEnd(start: CameraView, move: CameraMove): CameraView {
  const [x, y, z] = start.position;
  const [tx, ty] = start.look_at;
  const dx = tx - x;
  const dy = ty - y;
  const at = (px: number, py: number): CameraView => ({ ...start, position: [round(px), round(py), z] });
  switch (move) {
    case "static":
      return start;
    case "push":
      return at(x + dx * 0.35, y + dy * 0.35);
    case "pull":
      return at(x - dx * 0.35, y - dy * 0.35);
    case "left":
    case "right": {
      // Проезд параллельный: точка взгляда едет вместе с камерой.
      const length = Math.hypot(dx, dy) || 1;
      const sign = move === "right" ? 1 : -1;
      const sx = (sign * 1.2 * dy) / length;
      const sy = (sign * -1.2 * dx) / length;
      return {
        ...at(x + sx, y + sy),
        look_at: [round(tx + sx), round(ty + sy), start.look_at[2]],
      };
    }
    case "orbit": {
      const angle = (35 * Math.PI) / 180;
      return at(
        tx - dx * Math.cos(angle) + dy * Math.sin(angle),
        ty - dx * Math.sin(angle) - dy * Math.cos(angle),
      );
    }
  }
}

export const BLOCKOUT_WORKFLOW = "blender-blockout-v1";

/** Черновик подходит шоту, пока у шота не поменяли длину и FPS. */
export function matchesShot(
  item: Pick<Blockout, "frames" | "fps">,
  shot: { target_duration_frames: number | null; timeline_fps: number | null },
): boolean {
  return item.frames === (shot.target_duration_frames ?? 73) && item.fps === (shot.timeline_fps ?? 24);
}

export const KEYFRAME_PREFIX =
  "Turn the grey 3D blockout from image 1 into a photorealistic film still. Keep the exact camera angle, " +
  "composition, positions, sizes and poses from image 1.";
