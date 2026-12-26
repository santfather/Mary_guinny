import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { ShotDetail } from "../api/types";
import {
  CAMERA_MOVES,
  KEYFRAME_PREFIX,
  cameraEnd,
  defaultDraft,
  fromScene,
  matchesShot,
  newObject,
  toScene,
  withMotion,
  type BlockoutKind,
  type BlockoutList,
  type BlockoutPose,
  type Draft,
  type DraftObject,
  type Moment,
  type Vec3,
} from "../blockout";
import { errorMessage } from "../errorMessage";
import { sizeLabel, suggestedClips, type MotionLibrary, type MotionMatch } from "../motion";
import { Button } from "../ui/Button";
import { JobProgress } from "./JobProgress";

/** DECISIONS §4.37: расставить болванки и камеру, отрендерить черновик в Blender. */

const PLAN = 11; // сторона плана сверху, метры
const POSES: { id: BlockoutPose; label: string }[] = [
  { id: "stand", label: "стоит" },
  { id: "sit", label: "сидит" },
  { id: "reach", label: "тянет руку" },
  { id: "arms_up", label: "руки вверх" },
  { id: "zombie", label: "обе руки вперёд" },
];

function NumberField({ label, value, step = 0.1, onChange }: {
  label: string;
  value: number;
  step?: number;
  onChange: (value: number) => void;
}) {
  return (
    <label className="field blockout__number">
      <span>{label}</span>
      <input
        type="number"
        step={step}
        value={value}
        onChange={(event) => {
          if (Number.isFinite(event.target.valueAsNumber)) onChange(event.target.valueAsNumber);
        }}
      />
    </label>
  );
}

function PlanView({ draft, moment, selected, onSelect, onMove }: {
  draft: Draft;
  moment: Moment;
  selected: number;
  onSelect: (index: number) => void;
  onMove: (target: number | "camera" | "look", x: number, y: number) => void;
}) {
  const svg = useRef<SVGSVGElement | null>(null);
  const dragging = useRef<number | "camera" | "look" | null>(null);
  const camera = draft.camera[moment];

  function drag(event: React.PointerEvent): void {
    if (dragging.current === null || svg.current === null) return;
    const box = svg.current.getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width - 0.5) * PLAN;
    const y = (0.5 - (event.clientY - box.top) / box.height) * PLAN;
    onMove(dragging.current, Math.round(x * 20) / 20, Math.round(y * 20) / 20);
  }

  function grab(target: number | "camera" | "look") {
    return (event: React.PointerEvent) => {
      event.preventDefault();
      svg.current?.setPointerCapture(event.pointerId);
      dragging.current = target;
      if (typeof target === "number") onSelect(target);
    };
  }

  return (
    <svg
      ref={svg}
      className="blockout__plan"
      viewBox={`${-PLAN / 2} ${-PLAN / 2} ${PLAN} ${PLAN}`}
      role="img"
      aria-label="План сцены сверху"
      onPointerMove={drag}
      onPointerUp={() => { dragging.current = null; }}
      onPointerCancel={() => { dragging.current = null; }}
    >
      {draft.room !== null && (
        <rect
          className="blockout__room"
          x={-draft.room.width / 2}
          y={-draft.room.depth / 2}
          width={draft.room.width}
          height={draft.room.depth}
        />
      )}
      {draft.objects.map((object, index) => {
        const { position, turn } = object[moment];
        const [width, depth] = object.kind === "figure" ? [0.5, 0.35] : object.size;
        return (
          <g
            key={index}
            className={`blockout__object ${index === selected ? "is-selected" : ""}`}
            transform={`translate(${position[0]} ${-position[1]}) rotate(${-turn})`}
            onPointerDown={grab(index)}
          >
            <circle className="blockout__hit" r={0.45} />
            {object.kind === "box" ? (
              <rect x={-width / 2} y={-depth / 2} width={width} height={depth} />
            ) : (
              <ellipse rx={width / 2} ry={depth / 2} />
            )}
            {object.kind === "figure" && <line x1={0} y1={0} x2={0} y2={0.4} />}
            <title>{object.name}</title>
          </g>
        );
      })}
      <line
        className="blockout__sight"
        x1={camera.position[0]}
        y1={-camera.position[1]}
        x2={camera.look_at[0]}
        y2={-camera.look_at[1]}
      />
      <circle className="blockout__look" cx={camera.look_at[0]} cy={-camera.look_at[1]} r={0.13} onPointerDown={grab("look")}>
        <title>Куда смотрит камера</title>
      </circle>
      <circle className="blockout__camera" cx={camera.position[0]} cy={-camera.position[1]} r={0.22} onPointerDown={grab("camera")}>
        <title>Камера</title>
      </circle>
    </svg>
  );
}

export function BlockoutPanel({ shot, list, onRendered, onReferencesChanged, onChanged }: {
  shot: ShotDetail;
  list: BlockoutList;
  onRendered: () => void;
  onReferencesChanged: () => void;
  onChanged: () => void;
}) {
  const latest = list.items[0] ?? null;
  const [draft, setDraft] = useState<Draft>(() => {
    const scene = list.items.find((item) => item.scene !== null)?.scene ?? null;
    return scene !== null ? fromScene(scene) : defaultDraft();
  });
  const [moment, setMoment] = useState<Moment>("start");
  const [selected, setSelected] = useState(0);
  const [showDepth, setShowDepth] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [framePrompt, setFramePrompt] = useState("");
  const [frameJobId, setFrameJobId] = useState<string | null>(null);

  // §4.39: движение подбирается по промту шота; у нового черновика — сразу героям по порядку.
  const [library, setLibrary] = useState<MotionLibrary | null>(null);
  const [matches, setMatches] = useState<MotionMatch[]>([]);
  const fresh = useRef(!list.items.some((item) => item.scene !== null));
  const promptId = shot.current_prompt?.id ?? null;
  useEffect(() => {
    let active = true;
    Promise.all([api.motionLibrary(), api.motionMatch(shot.id)])
      .then(([nextLibrary, nextMatches]) => {
        if (!active) return;
        setLibrary(nextLibrary);
        setMatches(nextMatches);
        const clips = suggestedClips(nextMatches);
        if (clips.length === 0 || !fresh.current) return;
        fresh.current = false;
        setDraft((current) => ({
          ...current,
          objects: current.objects.map((item, index) => {
            const clip = clips[index];
            return clip !== undefined && item.kind === "figure" && !item.motion ? withMotion(item, clip) : item;
          }),
        }));
      })
      .catch((failure: unknown) => { if (active) setError(errorMessage(failure)); });
    return () => { active = false; };
  }, [shot.id, promptId]);

  const object = draft.objects[selected] ?? null;
  const camera = draft.camera[moment];
  const looks = shot.references
    .map((link) => link.reference)
    .filter((asset) => asset.mime_type?.startsWith("image/") && asset.role !== "blockout_frame")
    .slice(0, 4);

  async function run(key: string, action: () => Promise<void>): Promise<void> {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  function patchObject(patch: Partial<DraftObject>): void {
    setDraft((current) => ({
      ...current,
      objects: current.objects.map((item, index) => (index === selected ? { ...item, ...patch } : item)),
    }));
  }

  function place(item: DraftObject, position: Vec3, turn: number): DraftObject {
    const next = { position, turn };
    // Пока конец совпадает с началом, объект стоит на месте и двигается целиком.
    const parked = JSON.stringify(item.start) === JSON.stringify(item.end);
    if (moment === "end") return { ...item, end: next };
    return parked ? { ...item, start: next, end: next } : { ...item, start: next };
  }

  function setCamera(patch: Partial<typeof camera>): void {
    setDraft((current) => {
      const { start, end } = current.camera;
      const next = { ...current.camera[moment], ...patch };
      const parked = JSON.stringify(start) === JSON.stringify(end);
      if (moment === "end") return { ...current, camera: { start, end: next } };
      return { ...current, camera: { start: next, end: parked ? next : end } };
    });
  }

  function move(target: number | "camera" | "look", x: number, y: number): void {
    if (target === "camera") setCamera({ position: [x, y, camera.position[2]] });
    else if (target === "look") setCamera({ look_at: [x, y, camera.look_at[2]] });
    else {
      setDraft((current) => ({
        ...current,
        objects: current.objects.map((item, index) =>
          index === target ? place(item, [x, y, item[moment].position[2]], item[moment].turn) : item,
        ),
      }));
    }
  }

  const rendered = () => {
    onRendered();
    onReferencesChanged();
    onChanged();
  };

  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Черновик 3D</h2>
        <span className={list.blender_available ? "badge badge--ok" : "badge"}>
          {list.blender_available ? "Blender" : "Blender не найден"}
        </span>
      </div>
      <p className="muted">
        Расставь болванки и камеру на плане сверху. Черновик задаёт положение людей и движение камеры;
        лица, свет и стиль берутся из стартового кадра.
      </p>

      {matches.map((item) => (
        <p key={item.species} className={item.status === "found" ? "muted" : "warn"}>
          {item.message}
          {item.status === "found" && `: ${item.clips.map((clip) => clip.title).join(", ")}`}
          {item.status === "not_installed" && item.sources[0] !== undefined && (
            <> (<a href={item.sources[0].url} target="_blank" rel="noreferrer">{item.sources[0].license}</a>)</>
          )}
        </p>
      ))}

      <div className="blockout__bar">
        <div className="shot-stage-toggle" role="group" aria-label="Момент шота">
          <button type="button" className={moment === "start" ? "is-active" : ""} onClick={() => setMoment("start")}>Начало</button>
          <button type="button" className={moment === "end" ? "is-active" : ""} onClick={() => setMoment("end")}>Конец</button>
        </div>
        <label className="field field--inline">
          <span>Кадр</span>
          <select value={draft.portrait ? "p" : "l"} onChange={(event) => setDraft({ ...draft, portrait: event.target.value === "p" })}>
            <option value="l">832×448</option>
            <option value="p">448×832</option>
          </select>
        </label>
        <label className="field field--inline">
          <input
            type="checkbox"
            checked={draft.room !== null}
            onChange={(event) => setDraft({ ...draft, room: event.target.checked ? defaultDraft().room : null })}
          />
          <span>Комната</span>
        </label>
      </div>

      <PlanView draft={draft} moment={moment} selected={selected} onSelect={setSelected} onMove={move} />

      <div className="reference__actions">
        {(["figure", "box", "cylinder", "sphere"] as BlockoutKind[]).map((kind) => (
          <Button
            key={kind}
            size="sm"
            type="button"
            disabled={draft.objects.length >= 20}
            onClick={() => {
              setSelected(draft.objects.length);
              setDraft({ ...draft, objects: [...draft.objects, newObject(kind, draft.objects.length + 1)] });
            }}
          >
            {{ figure: "+ Герой", box: "+ Коробка", cylinder: "+ Цилиндр", sphere: "+ Шар" }[kind]}
          </Button>
        ))}
      </div>

      {object !== null && (
        <div className="blockout__fields">
          <label className="field">
            <span>Объект</span>
            <input value={object.name} maxLength={40} onChange={(event) => patchObject({ name: event.target.value })} />
          </label>
          {object.kind === "figure" ? (
            <>
              <label className="field">
                <span>Поза</span>
                <select value={object.pose} onChange={(event) => patchObject({ pose: event.target.value as BlockoutPose })}>
                  {POSES.map((pose) => <option key={pose.id} value={pose.id}>{pose.label}</option>)}
                </select>
              </label>
              <label className="field">
                <span>Готовое движение</span>
                <select
                  value={object.motion?.clip ?? ""}
                  onChange={(event) => patchObject(withMotion(object, library?.clips.find((clip) => clip.id === event.target.value) ?? null))}
                >
                  <option value="">нет, только поза</option>
                  {object.motion && !library?.clips.some((clip) => clip.id === object.motion?.clip) && (
                    <option value={object.motion.clip}>{object.motion.clip}</option>
                  )}
                  {library?.clips.map((clip) => <option key={clip.id} value={clip.id}>{clip.title}</option>)}
                </select>
              </label>
              <NumberField label={sizeLabel(library?.clips.find((clip) => clip.id === object.motion?.clip))} value={object.height} step={0.05} onChange={(height) => patchObject({ height })} />
            </>
          ) : (
            (["Ширина", "Глубина", "Высота"] as const).map((label, axis) => (
              <NumberField
                key={label}
                label={`${label}, м`}
                value={object.size[axis]!}
                onChange={(value) => patchObject({ size: object.size.map((old, index) => (index === axis ? value : old)) as Vec3 })}
              />
            ))
          )}
          <NumberField
            label="Поворот, °"
            step={5}
            value={object[moment].turn}
            onChange={(turn) => patchObject(place(object, object[moment].position, turn))}
          />
          <NumberField
            label="Над полом, м"
            value={object[moment].position[2]}
            onChange={(z) => patchObject(place(object, [object[moment].position[0], object[moment].position[1], z], object[moment].turn))}
          />
          <Button
            size="sm"
            variant="danger"
            type="button"
            disabled={draft.objects.length === 1}
            onClick={() => {
              setDraft({ ...draft, objects: draft.objects.filter((_, index) => index !== selected) });
              setSelected(0);
            }}
          >
            Убрать
          </Button>
        </div>
      )}

      <div className="blockout__fields">
        <label className="field">
          <span>Движение камеры</span>
          <select
            value=""
            onChange={(event) => {
              const choice = CAMERA_MOVES.find((item) => item.id === event.target.value);
              if (choice === undefined) return;
              setDraft({ ...draft, camera: { start: draft.camera.start, end: cameraEnd(draft.camera.start, choice.id) } });
            }}
          >
            <option value="">выбрать…</option>
            {CAMERA_MOVES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label>
        <NumberField label="Высота камеры, м" value={camera.position[2]} onChange={(z) => setCamera({ position: [camera.position[0], camera.position[1], z] })} />
        <NumberField label="Высота взгляда, м" value={camera.look_at[2]} onChange={(z) => setCamera({ look_at: [camera.look_at[0], camera.look_at[1], z] })} />
        <NumberField label="Объектив, мм" value={camera.lens} step={1} onChange={(lens) => setCamera({ lens })} />
      </div>

      <div className="actions">
        <Button
          type="button"
          variant="approve"
          loading={busy === "render"}
          disabled={busy !== null || !list.blender_available}
          onClick={() => void run("render", async () => { await api.createBlockout(shot.id, toScene(draft)); rendered(); })}
        >
          Собрать черновик
        </Button>
      </div>
      {error !== null && <p className="alert" role="alert">{error}</p>}
      {notice !== null && <p className="notice">{notice}</p>}

      {latest !== null && (
        <>
          <div className="panel__head">
            <h3>Последний черновик</h3>
            <span className="muted">{latest.frames} кадров{latest.edited_in_blender ? " · из Blender" : ""}</span>
          </div>
          {!matchesShot(latest, shot) && <p className="warn">Длина или FPS шота изменились: собери черновик заново.</p>}
          <video className="blockout__video" src={showDepth ? latest.depth_content_url : latest.gray_content_url} controls loop muted preload="metadata" />
          <div className="reference__actions">
            <Button size="sm" type="button" onClick={() => setShowDepth(!showDepth)}>{showDepth ? "Показать сцену" : "Показать глубину"}</Button>
            <Button
              size="sm"
              type="button"
              disabled={busy !== null || !list.blender_available}
              onClick={() => void run("open", async () => {
                await api.openBlockout(shot.id, latest.attempt_id);
                setNotice("Сцена открывается в Blender. Поправь, сохрани (⌘S) и нажми «Забрать из Blender».");
              })}
            >
              Править в Blender
            </Button>
            <Button
              size="sm"
              type="button"
              loading={busy === "rerender"}
              disabled={busy !== null || !list.blender_available}
              onClick={() => void run("rerender", async () => { await api.rerenderBlockout(shot.id, latest.attempt_id); rendered(); })}
            >
              Забрать из Blender
            </Button>
          </div>

          <h3>Стартовый кадр по черновику</h3>
          <p className="muted">
            FLUX раскрасит первый кадр черновика.
            {looks.length > 0 && ` Референсы шота подключатся как image 2${looks.length > 1 ? `…${looks.length + 1}` : ""}.`}
          </p>
          <label className="field">
            <span>Кто и что в кадре</span>
            <textarea
              rows={3}
              value={framePrompt}
              placeholder="Dim old office with green walls. On the left, the man from image 2 in a dark suit…"
              onChange={(event) => setFramePrompt(event.target.value)}
            />
          </label>
          <Button
            size="sm"
            type="button"
            variant="approve"
            loading={busy === "frame"}
            disabled={busy !== null || framePrompt.trim() === ""}
            onClick={() => void run("frame", async () => {
              const queued = await api.refKeyframe(shot.id, {
                reference_asset_ids: [latest.frame_reference_id, ...looks.map((asset) => asset.id)],
                prompt: `${KEYFRAME_PREFIX} ${framePrompt.trim()}`,
                video_width: latest.width,
                video_height: latest.height,
                seed: null,
              });
              setFrameJobId(queued.job_id);
            })}
          >
            Собрать кадр
          </Button>
          {frameJobId !== null && <JobProgress jobId={frameJobId} projectId={shot.project_id} onSettled={onChanged} />}
        </>
      )}
    </section>
  );
}
