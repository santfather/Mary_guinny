import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { AttemptListItem, SceneSummary } from "../api/types";
import { attemptMetrics, attemptMeta, isPreviewAttempt } from "../attemptMeta";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";
import { ComparePlayer } from "../ui/ComparePlayer";

const PAGE_SIZE = 20;

const KIND_OPTIONS = [
  ["", "Все типы"],
  ["video", "Видео"],
  ["keyframe", "Keyframe"],
  ["postprocess", "Postprocess"],
] as const;

const STATUS_OPTIONS = [
  ["", "Все статусы"],
  ["pending", "В очереди"],
  ["running", "Идёт"],
  ["completed", "Завершён"],
  ["failed", "Ошибка"],
  ["cancelled", "Отменён"],
] as const;

/** Сравнивать можно только завершённые видео-попытки с артефактом. */
function comparable(attempt: AttemptListItem): boolean {
  // Preview-попытка — не кандидат в финальный ролик (WP-THERMAL-03/T-07).
  return (
    attempt.kind === "video" &&
    attempt.status === "completed" &&
    attempt.artifact_content_url !== null &&
    !isPreviewAttempt(attempt)
  );
}

function shotOptions(
  scenes: SceneSummary[],
  sceneId: string,
): { id: string; label: string }[] {
  return scenes
    .filter((scene) => sceneId === "" || scene.id === sceneId)
    .flatMap((scene) =>
      scene.shots.map((shot) => ({
        id: shot.id,
        label: `Сцена ${scene.sequence_no} · шот ${shot.sequence_no}`,
      })),
    );
}

export function AttemptsPage({ projectId }: { projectId: string }) {
  const [sceneId, setSceneId] = useState("");
  const [shotId, setShotId] = useState("");
  const [kind, setKind] = useState("video");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [view, setView] = useState<"grid" | "list">("grid");
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const scenes = useAsync(() => api.scenes(projectId), [projectId]);
  const attempts = useAsync(
    () =>
      api.projectAttempts(projectId, {
        scene_id: sceneId || undefined,
        shot_id: shotId || undefined,
        kind: kind || undefined,
        status: status || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
    [projectId, sceneId, shotId, kind, status, offset],
  );

  // Выбор для сравнения относится к текущей странице и текущим фильтрам.
  useEffect(() => {
    setCompareIds([]);
  }, [projectId, sceneId, shotId, kind, status, offset]);

  const page = attempts.state.status === "ready" ? attempts.state.data : null;
  const sceneList = scenes.state.status === "ready" ? scenes.state.data : [];
  const items = page?.items ?? [];
  const compared = compareIds
    .map((id) => items.find((item) => item.id === id))
    .filter((item): item is AttemptListItem => item !== undefined);

  function reset(): void {
    setSceneId("");
    setShotId("");
    setKind("");
    setStatus("");
    setOffset(0);
  }

  function toggleCompare(attempt: AttemptListItem): void {
    setCompareIds((current) => {
      if (current.includes(attempt.id)) {
        return current.filter((id) => id !== attempt.id);
      }
      return [...current, attempt.id].slice(-4);
    });
  }

  async function makeCurrent(attempt: AttemptListItem): Promise<void> {
    setBusy(attempt.id);
    setError(null);
    setNotice(null);
    try {
      await api.approveAttempt(attempt.shot_id, attempt.id);
      setNotice(`Дубль шота ${attempt.shot_sequence_no} стал текущим.`);
      attempts.reload();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Дубли</h1>
          <p className="muted">Все дубли проекта: сравнение и выбор лучшего.</p>
        </div>
      </header>

      <section className="filters-row">
        <details className="filter-chip">
          <summary>Сцена: {sceneId === "" ? "все" : `#${sceneList.find((scene) => scene.id === sceneId)?.sequence_no ?? "?"}`} ▾</summary>
          <select value={sceneId} onChange={(event) => { setSceneId(event.target.value); setShotId(""); setOffset(0); }}>
            <option value="">Все сцены</option>
            {sceneList.map((scene) => <option key={scene.id} value={scene.id}>Сцена {scene.sequence_no}{scene.title !== null && ` · ${scene.title}`}</option>)}
          </select>
        </details>
        <details className={`filter-chip ${shotId !== "" ? "is-active" : ""}`}>
          <summary>Шот: {shotId === "" ? "все" : `#${shotOptions(sceneList, sceneId).find((item) => item.id === shotId)?.label ?? "?"}`} ▾</summary>
          <select value={shotId} onChange={(event) => { setShotId(event.target.value); setOffset(0); }}>
            <option value="">Все шоты</option>
            {shotOptions(sceneList, sceneId).map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
          </select>
        </details>
        <details className={`filter-chip ${kind !== "" ? "is-active" : ""}`}>
          <summary>Тип: {KIND_OPTIONS.find(([value]) => value === kind)?.[1] ?? "все"} ▾</summary>
          <select value={kind} onChange={(event) => { setKind(event.target.value); setOffset(0); }}>
            {KIND_OPTIONS.map(([option, label]) => <option key={option} value={option}>{label}</option>)}
          </select>
        </details>
        <details className={`filter-chip ${status !== "" ? "is-active" : ""}`}>
          <summary>Статус: {STATUS_OPTIONS.find(([value]) => value === status)?.[1] ?? "все"} ▾</summary>
          <select value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); }}>
            {STATUS_OPTIONS.map(([option, label]) => <option key={option} value={option}>{label}</option>)}
          </select>
        </details>
        <Button type="button" variant="ghost" size="sm" onClick={reset}>Сбросить</Button>
        <div className="segmented" role="group" aria-label="Вид дублей">
          <button type="button" className={view === "grid" ? "is-active" : ""} onClick={() => setView("grid")}>Сетка</button>
          <button type="button" className={view === "list" ? "is-active" : ""} onClick={() => setView("list")}>Список</button>
        </div>
      </section>

      {error !== null && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}

      {notice !== null && <p className="notice">{notice}</p>}

      {compared.length >= 2 && (
        <section className="panel">
          <div className="panel__head">
            <h2>Сравнение {compared.length}</h2>
            <Button type="button" variant="secondary" size="sm" onClick={() => setCompareIds([])}>Очистить</Button>
          </div>
          <ComparePlayer attempts={compared} />
          <CompareMetrics attempts={compared} />
        </section>
      )}

      {attempts.state.status === "loading" && (
        <StateView kind="loading" title="Загрузка попыток" />
      )}

      {attempts.state.status === "error" && (
        <StateView
          kind="error"
          title="Не удалось загрузить попытки"
          message={attempts.state.error.message}
          onRetry={attempts.reload}
        />
      )}

      {page !== null && page.total === 0 && (
        <StateView
          kind="empty"
          title="Попыток нет"
          message="Измените фильтры или запустите рендер шота."
        />
      )}

      {page !== null && page.items.length > 0 && (
        <>
          {view === "grid" ? (
            <div className="attempts-grid">
              {page.items.map((attempt) => (
                <AttemptGridCard
                  key={attempt.id}
                  attempt={attempt}
                  selected={compareIds.includes(attempt.id)}
                  canCompare={comparable(attempt)}
                  compareLimit={compareIds.length >= 4}
                  playing={playingId === attempt.id}
                  busy={busy !== null}
                  onPlay={() => setPlayingId(attempt.id)}
                  onStop={() => setPlayingId(null)}
                  onCompare={() => toggleCompare(attempt)}
                  onMakeCurrent={() => void makeCurrent(attempt)}
                />
              ))}
            </div>
          ) : (
            <ul className="list">
              {page.items.map((attempt) => {
                const isVideo = attempt.kind === "video";
                const selected = compareIds.includes(attempt.id);
                const canCompare = comparable(attempt);
                return (
                  <li key={attempt.id} className="list__item list__item--attempt">
                    {attempt.artifact_content_url !== null &&
                      (isVideo ? (
                        <video className="attempt-video" controls preload="metadata" src={attempt.artifact_content_url} />
                      ) : (
                        <img className="thumb" src={attempt.artifact_content_url} alt="Кадр попытки" />
                      ))}
                    <div className="list__main">
                      <div className="list__meta">
                        <a href={`#/shots/${attempt.shot_id}`}><strong>Шот {attempt.shot_sequence_no}</strong></a>
                        {attempt.scene_title !== null && <span className="muted">{attempt.scene_title}</span>}
                        <span className="muted">{attempt.kind}</span>
                        <StatusBadge status={attempt.status} />
                        {isPreviewAttempt(attempt) && <span className="badge">preview</span>}
                        {attempt.approved && <span className="badge badge--ok">утверждённый дубль</span>}
                        {attempt.job_id !== null && <span className="muted mono">job {attempt.job_id.slice(0, 8)}</span>}
                      </div>
                      <span className="muted">{new Date(attempt.created_at).toLocaleString()}</span>
                      <AttemptParamSummary attempt={attempt} />
                    </div>
                    <div className="list__actions">
                      {canCompare && (
                        <label className="field field--inline">
                          <input type="checkbox" checked={selected} disabled={!selected && compareIds.length >= 4} onChange={() => toggleCompare(attempt)} />
                          <span>Сравнить</span>
                        </label>
                      )}
                      {canCompare && (
                        <Button type="button" variant="approve" size="sm" disabled={busy !== null || attempt.approved} onClick={() => void makeCurrent(attempt)}>
                          {attempt.approved ? "Текущий" : "Сделать текущей"}
                        </Button>
                      )}
                      <a className="button button--small" href={`#/shots/${attempt.shot_id}`}>К шоту</a>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="pager">
            <Button type="button" variant="secondary" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>← Назад</Button>
            <span className="muted">{offset + 1}–{Math.min(offset + page.limit, page.total)} из {page.total}</span>
            <Button type="button" variant="secondary" size="sm" disabled={offset + page.limit >= page.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Вперёд →</Button>
          </div>
        </>
      )}
    </section>
  );
}


function humanChips(attempt: AttemptListItem): string[] {
  const values = attempt.render_parameters ?? {};
  const number = (keys: string[]) => {
    for (const key of keys) if (typeof values[key] === "number") return values[key] as number;
    return null;
  };
  const seed = attempt.seed ?? number(["seed"]);
  const width = number(["width"]);
  const height = number(["height"]);
  const frames = number(["num_frames", "frames"]);
  const fps = number(["frame_rate", "fps"]);
  const preset = typeof values.preset === "string" ? values.preset : null;
  return [
    seed === null ? null : `Seed ${seed}`,
    width === null || height === null ? null : `${width}×${height}`,
    frames === null ? null : `${Math.round(frames)} к${fps === null ? "" : ` · ${fps} fps`}`,
    preset === null ? null : `Пресет ${preset}`,
  ].filter((value): value is string => value !== null).slice(0, 4);
}

function shortenDetails(text: string): string {
  return text
    .replace(/\b[0-9a-f]{16,}\b/gi, (value) => `${value.slice(0, 8)}…`)
    .replace(/\b\d{6,}\b/g, (value) => `${value.slice(0, 4)}…`);
}

function AttemptParamSummary({ attempt }: { attempt: AttemptListItem }) {
  const meta = attemptMeta(attempt);
  const chips = humanChips(attempt);
  return (
    <div className="attempt-params">
      {chips.map((chip) => <span className="metric-chip" key={chip}>{chip}</span>)}
      {(meta.parameters.length > 0 || meta.summary.length > 0) && (
        <details>
          <summary>Подробнее</summary>
          <span className="mono muted">{shortenDetails(meta.summary.join(" · "))}</span>
          {meta.parameters.length > 0 && <span className="mono muted">{shortenDetails(meta.parameters.join(" · "))}</span>}
        </details>
      )}
    </div>
  );
}

function AttemptGridCard({ attempt, selected, canCompare, compareLimit, playing, busy, onPlay, onStop, onCompare, onMakeCurrent }: {
  attempt: AttemptListItem;
  selected: boolean;
  canCompare: boolean;
  compareLimit: boolean;
  playing: boolean;
  busy: boolean;
  onPlay: () => void;
  onStop: () => void;
  onCompare: () => void;
  onMakeCurrent: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (video.current === null) return;
    if (playing) void video.current.play();
    else video.current.pause();
  }, [playing]);
  const metrics = attemptMetrics(attempt);
  const chips = metrics.filter((metric) => ["duration", "render", "peak"].includes(metric.key) && metric.value !== "—");
  return (
    <article className={`attempt-grid-card attempt-card ${selected ? "is-selected" : ""}`} onMouseEnter={onPlay} onMouseLeave={onStop}>
      <a className="attempt-grid-card__media" href={`#/shots/${attempt.shot_id}`} aria-label={`Шот ${attempt.shot_sequence_no}`}>
        {attempt.artifact_content_url !== null && attempt.kind === "video" ? (
          <video ref={video} src={attempt.artifact_content_url} muted loop playsInline preload="metadata" />
        ) : attempt.artifact_content_url !== null ? (
          <img src={attempt.artifact_content_url} alt="Кадр попытки" />
        ) : <span>Нет артефакта</span>}
        {attempt.approved && <span className="attempt-grid-card__star" title="Утверждённый дубль">★</span>}
      </a>
      <div className="attempt-grid-card__body">
        <div className="list__meta"><strong>Шот {attempt.shot_sequence_no}</strong><StatusBadge status={attempt.status} /></div>
        {attempt.scene_title !== null && <span className="muted">{attempt.scene_title}</span>}
        <div className="metric-chips">{chips.map((metric) => <span className="metric-chip" key={metric.key}>{metric.label}: {metric.value}</span>)}</div>
        <AttemptParamSummary attempt={attempt} />
        <div className="attempt-grid-card__actions">
          {canCompare && <label className="field field--inline"><input type="checkbox" checked={selected} disabled={!selected && compareLimit} onChange={onCompare} /><span>Сравнить</span></label>}
          {canCompare && <Button type="button" variant="approve" size="sm" disabled={busy || attempt.approved} onClick={onMakeCurrent}>{attempt.approved ? "Текущий" : "Утвердить"}</Button>}
        </div>
      </div>
    </article>
  );
}

function CompareMetrics({ attempts }: { attempts: AttemptListItem[] }) {
  const rows = attemptMetrics(attempts[0]);
  return (
    <div className="compare-metrics" role="region" aria-label="Метрики дублей">
      <div className="compare-metrics__row compare-metrics__head" style={{ gridTemplateColumns: `1.4fr repeat(${attempts.length}, minmax(80px, 1fr))` }}>
        <span>Метрика</span>
        {attempts.map((attempt) => <span key={attempt.id}>Шот {attempt.shot_sequence_no}</span>)}
      </div>
      {rows.map((row) => {
        const values = attempts.map((attempt) => attemptMetrics(attempt).find((item) => item.key === row.key) ?? row);
        const numeric = values.map((item) => item.numeric);
        const best = row.better === null ? null : row.better === "lower"
          ? Math.min(...numeric.filter((value): value is number => value !== null))
          : Math.max(...numeric.filter((value): value is number => value !== null));
        return (
          <div className="compare-metrics__row" key={row.key} style={{ gridTemplateColumns: `1.4fr repeat(${attempts.length}, minmax(80px, 1fr))` }}>
            <span>{row.label}</span>
            {values.map((value, index) => (
              <strong key={attempts[index].id} className={best !== null && value.numeric === best ? "is-best" : ""} title={row.key === "face" ? "Появится после backend-пакета B1" : undefined}>
                {value.value}
              </strong>
            ))}
          </div>
        );
      })}
    </div>
  );
}
