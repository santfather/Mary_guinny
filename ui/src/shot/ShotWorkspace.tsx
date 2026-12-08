import type { SceneSummary, ShotDetail } from "../api/types";

export type ShotTab = "prompt" | "frame" | "render" | "refs" | "takes" | "lab";

export function ShotWorkspaceNav({ shot, tab, onTab, scenes }: {
  shot: ShotDetail;
  tab: ShotTab;
  onTab: (tab: ShotTab) => void;
  scenes: SceneSummary[];
}) {
  const scene = scenes.find((item) => item.id === shot.scene_id);
  const items = scene?.shots ?? [];
  const tabs: { id: ShotTab; label: string }[] = [
    { id: "prompt", label: "Промпт" },
    { id: "frame", label: "Кадр" },
    { id: "render", label: "Рендер" },
    { id: "refs", label: "Референсы" },
    { id: "takes", label: "Дубли" },
    { id: "lab", label: "Лаборатория β" },
  ];
  return (
    <div className="shot-workspace-nav">
      <div className="shot-rail" aria-label="Шоты сцены">
        {items.map((item) => (
          <a key={item.id} className={`shot-rail__item ${item.id === shot.id ? "is-active" : ""}`} href={`#/shots/${item.id}`} title={`Шот ${item.sequence_no}`}>
            {item.start_keyframe_content_url !== null ? <img src={item.start_keyframe_content_url} alt="" loading="lazy" /> : <span>{item.sequence_no}</span>}
            <small>{String(item.sequence_no).padStart(2, "0")}</small>
          </a>
        ))}
      </div>
      <nav className="shot-tabs" aria-label="Разделы шота">
        {tabs.map((item) => (
          <button key={item.id} type="button" className={`shot-tab ${tab === item.id ? "is-active" : ""}`} aria-pressed={tab === item.id} onClick={() => onTab(item.id)}>
            {item.label}
          </button>
        ))}
      </nav>
    </div>
  );
}

export function ShotStage({ shot }: { shot: ShotDetail }) {
  const approved = shot.attempts.find((attempt) => attempt.id === shot.approved_attempt_id && attempt.artifact_content_url !== null);
  const current = approved ?? shot.attempts.find((attempt) => attempt.artifact_content_url !== null);
  return (
    <div className="shot-stage">
      {current?.artifact_content_url !== null && current !== undefined ? (
        <video className="shot-stage__media" src={current.artifact_content_url} controls preload="metadata" />
      ) : shot.start_keyframe_content_url !== null ? (
        <img className="shot-stage__media" src={shot.start_keyframe_content_url} alt="Стартовый кадр шота" />
      ) : (
        <div className="shot-stage__empty"><span>Нет кадра</span><small>Подтвердите стартовый кадр в инспекторе</small></div>
      )}
      <div className="shot-stage__caption">
        <strong>Шот {shot.sequence_no}</strong>
        <span>{approved !== undefined ? "утверждённый дубль" : current !== undefined ? "последний дубль" : "стартовый кадр"}</span>
      </div>
    </div>
  );
}

export function ShotTakesStrip({ shot }: { shot: ShotDetail }) {
  if (shot.attempts.length === 0) return null;
  return (
    <div className="shot-takes-strip" aria-label="Дубли шота">
      <span className="shot-takes-strip__label">ДУБЛИ</span>
      {shot.attempts.slice(-8).map((attempt) => (
        <a key={attempt.id} className={`shot-take ${shot.approved_attempt_id === attempt.id ? "is-approved" : ""}`} href={attempt.artifact_content_url ?? "#"} title={`${attempt.kind} · ${attempt.status}`}>
          {attempt.artifact_content_url !== null && attempt.kind === "video" ? <video src={attempt.artifact_content_url} preload="metadata" muted /> : <span className="shot-take__empty">KF</span>}
          <small>{attempt.status === "completed" ? "✓" : attempt.status.slice(0, 4)}{shot.approved_attempt_id === attempt.id ? " ★" : ""}</small>
        </a>
      ))}
    </div>
  );
}
