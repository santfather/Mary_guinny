import type { Attempt, SceneSummary, ShotDetail } from "../api/types";
import { ComparePlayer } from "../ui/ComparePlayer";
import { BLOCKOUT_WORKFLOW } from "../blockout";
import { Icon } from "../ui/icons";

export type ShotTab = "prompt" | "frame" | "render" | "refs" | "takes" | "lab" | "draft";

export const SHOT_TABS: { id: ShotTab; label: string; key: string }[] = [
  { id: "prompt", label: "Промпт", key: "1" },
  { id: "draft", label: "3D", key: "7" },
  { id: "frame", label: "Кадр", key: "2" },
  { id: "render", label: "Рендер", key: "3" },
  { id: "refs", label: "Референсы", key: "4" },
  { id: "takes", label: "Дубли", key: "5" },
  { id: "lab", label: "Лаборатория β", key: "6" },
];

export function ShotRail({ shot, scenes }: { shot: ShotDetail; scenes: SceneSummary[] }) {
  const scene = scenes.find((item) => item.id === shot.scene_id);
  const items = scene?.shots ?? [];
  return (
    <div className="shot-rail" aria-label="Шоты сцены">
      {items.map((item) => (
        <a key={item.id} className={`shot-rail__item ${item.id === shot.id ? "is-active" : ""}`} href={`#/shots/${item.id}`} title={`Шот ${item.sequence_no}`}>
          {item.start_keyframe_content_url !== null ? <img src={item.start_keyframe_content_url} alt="" loading="lazy" /> : <span>{item.sequence_no}</span>}
          <small>{String(item.sequence_no).padStart(2, "0")}</small>
        </a>
      ))}
    </div>
  );
}

export function ShotTabs({ tab, onTab }: { tab: ShotTab; onTab: (tab: ShotTab) => void }) {
  return (
    <nav className="shot-tabs" aria-label="Разделы шота">
      {SHOT_TABS.map((item) => (
        <button
          key={item.id}
          type="button"
          className={`shot-tab ${tab === item.id ? "is-active" : ""}`}
          aria-pressed={tab === item.id}
          title={`${item.label} · ${item.key}`}
          onClick={() => onTab(item.id)}
        >
          {item.label}
          <kbd aria-hidden="true">{item.key}</kbd>
        </button>
      ))}
    </nav>
  );
}

function TakePreview({ attempt }: { attempt: Attempt }) {
  if (attempt.artifact_content_url === null) return <span className="shot-take__empty">—</span>;
  if (attempt.kind === "video" || attempt.workflow_version === BLOCKOUT_WORKFLOW) return <video src={attempt.artifact_content_url} preload="metadata" muted />;
  return <img src={attempt.artifact_content_url} alt="Кадр дубля" loading="lazy" />;
}

export function ShotTakesStrip({ shot, selectedIds, onSelect }: {
  shot: ShotDetail;
  selectedIds: string[];
  onSelect: (attempt: Attempt, shift: boolean) => void;
}) {
  if (shot.attempts.length === 0) return null;
  return (
    <div className="shot-takes-strip" aria-label="Дубли шота">
      <span className="shot-takes-strip__label">ДУБЛИ</span>
      <div className="shot-takes-strip__list">
        {shot.attempts.map((attempt) => {
          const active = selectedIds.includes(attempt.id);
          const approved = shot.approved_attempt_id === attempt.id;
          const status = attempt.status === "completed" ? "✓" : attempt.status === "failed" ? "✗" : attempt.status === "running" || attempt.status === "pending" ? "⏳" : "•";
          return (
            <div key={attempt.id} className={`shot-take ${active ? "is-selected" : ""} ${approved ? "is-approved" : ""}`} title={`${attempt.kind} · ${attempt.status}`}>
              <button type="button" className="shot-take__select" onClick={(event) => onSelect(attempt, event.shiftKey)} aria-pressed={active}>
                <TakePreview attempt={attempt} />
                <small>{status}{approved ? " ★" : ""}</small>
              </button>
              {attempt.artifact_content_url !== null && (
                <a className="shot-take__download" href={attempt.artifact_content_url} download aria-label="Скачать дубль" title="Скачать">
                  <Icon name="external" size={11} />
                </a>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function ShotStage({ shot, selected, compare, mode, videoRef }: {
  shot: ShotDetail;
  selected: Attempt | null;
  compare: Attempt[];
  mode: "single" | "compare";
  videoRef?: React.RefObject<HTMLVideoElement | null>;
}) {
  const approved = shot.attempts.find((attempt) => attempt.id === shot.approved_attempt_id && attempt.artifact_content_url !== null) ?? null;
  const latestVideo = [...shot.attempts].reverse().find((attempt) => attempt.kind === "video" && attempt.artifact_content_url !== null) ?? null;
  const current = selected ?? approved ?? latestVideo;
  const isCompare = mode === "compare" && compare.length >= 2;

  return (
    <div className={`shot-stage ${isCompare ? "is-compare" : ""}`}>
      {isCompare ? (
        <ComparePlayer attempts={compare} videoRef={videoRef} />
      ) : current !== null && current.artifact_content_url !== null ? (
        current.kind === "video" || current.workflow_version === BLOCKOUT_WORKFLOW ? (
          <video ref={videoRef} className="shot-stage__media" src={current.artifact_content_url} controls preload="metadata" />
        ) : (
          <img className="shot-stage__media" src={current.artifact_content_url} alt="Кадр выбранного дубля" />
        )
      ) : shot.start_keyframe_content_url !== null ? (
        <img className="shot-stage__media" src={shot.start_keyframe_content_url} alt="Стартовый кадр шота" />
      ) : (
        <div className="shot-stage__empty"><span>Нет кадра</span><small>Подтвердите стартовый кадр в инспекторе</small></div>
      )}
      <div className="shot-stage__caption">
        <strong>Шот {shot.sequence_no}</strong>
        <span>{isCompare ? `сравнение ${compare.length} дублей` : selected !== null ? "выбранный дубль" : approved !== null ? "утверждённый дубль" : latestVideo !== null ? "последний дубль" : "стартовый кадр"}</span>
      </div>
    </div>
  );
}
