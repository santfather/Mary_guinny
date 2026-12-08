import { useEffect, useState } from "react";

import { api } from "../api/client";
import { attemptMeta, isPreviewAttempt } from "../attemptMeta";
import type {
  Composition,
  CompositionRender,
  LayoutExport,
  ReferenceAsset,
  RenderQueued,
  ShotDetail,
} from "../api/types";
import { CompositionEditor } from "../components/CompositionEditor";
import { CompositionPreview } from "../components/CompositionPreview";
import { ContinuationPanel } from "../components/ContinuationPanel";
import { JobProgress } from "../components/JobProgress";
import { MouthAnimationPanel } from "../components/MouthAnimationPanel";
import { ReferencePicker } from "../components/ReferencePicker";
import { ScenePlanPanel } from "../components/ScenePlanPanel";
import { ShotReferences } from "../components/ShotReferences";
import { RefKeyframePanel } from "../components/RefKeyframePanel";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../errorMessage";

// WP-M8: панель lip sync видна только при включённом флаге сборки.
const LIPSYNC_ENABLED = import.meta.env.VITE_FEATURE_LIPSYNC === "true";

function layerAssets(assets: ReferenceAsset[]): ReferenceAsset[] {
  // Слои композиции — только изображения: голосовые референсы (role='voice') не картинки.
  return assets.filter(
    (asset) =>
      (asset.mime_type === null || asset.mime_type.startsWith("image/")) &&
      (asset.status === "approved" || asset.kind === "uploaded"),
  );
}

export function ShotDetailPage({ shotId }: { shotId: string }) {
  const detail = useAsync(() => api.shot(shotId), [shotId]);
  const [snapshot, setSnapshot] = useState<ShotDetail | null>(null);

  useEffect(() => {
    if (detail.state.status === "ready") setSnapshot(detail.state.data);
  }, [detail.state]);

  const shot = snapshot !== null && snapshot.id === shotId ? snapshot : null;

  if (shot === null) {
    if (detail.state.status === "error") {
      return (
        <StateView
          kind="error"
          title="Не удалось загрузить шот"
          message={detail.state.error.message}
          onRetry={detail.reload}
        />
      );
    }
    return <StateView kind="loading" title="Загрузка шота" />;
  }
  return <ShotDetailBody shot={shot} onReload={detail.reload} />;
}

function ShotDetailBody({ shot, onReload }: { shot: ShotDetail; onReload: () => void }) {
  const references = useAsync(
    () => api.projectReferences(shot.project_id),
    [shot.project_id],
  );
  const sceneShots = useAsync(
    () => api.scenes(shot.project_id),
    [shot.project_id],
  );
  const assets = references.state.status === "ready" ? references.state.data : [];
  const imageAssets = assets.filter(
    (asset) => asset.mime_type === null || asset.mime_type.startsWith("image/"),
  );
  const availableAssets = layerAssets(assets);

  const [editing, setEditing] = useState<Composition | null | "new">(null);
  const [rendered, setRendered] = useState<Record<number, CompositionRender>>({});
  const [exports, setExports] = useState<Record<number, LayoutExport>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Job последнего запуска рендера: из ответа очереди либо из свежей попытки.
  const [queuedJobId, setQueuedJobId] = useState<string | null>(null);
  // WPC-03: необязательный фиксированный seed; пусто — детерминированный воркером.
  const [seedText, setSeedText] = useState("");
  // §4.36: старт отрезка звука проекта для a2v; пусто — обычный I2V без звука.
  const [audioStartText, setAudioStartText] = useState("");
  const [promptText, setPromptText] = useState(shot.current_prompt?.prompt ?? "");
  const [negativePrompt, setNegativePrompt] = useState(
    shot.current_prompt?.negative_prompt ?? "",
  );
  const [promptError, setPromptError] = useState<string | null>(null);
  const [framesText, setFramesText] = useState(
    shot.target_duration_frames === null ? "" : String(shot.target_duration_frames),
  );
  const [fpsText, setFpsText] = useState(
    shot.timeline_fps === null ? "" : String(shot.timeline_fps),
  );
  const [shotEditError, setShotEditError] = useState<string | null>(null);
  useEffect(() => {
    setPromptText(shot.current_prompt?.prompt ?? "");
    setNegativePrompt(shot.current_prompt?.negative_prompt ?? "");
  }, [shot.current_prompt?.id]);
  useEffect(() => {
    setFramesText(
      shot.target_duration_frames === null ? "" : String(shot.target_duration_frames),
    );
    setFpsText(shot.timeline_fps === null ? "" : String(shot.timeline_fps));
  }, [shot.target_duration_frames, shot.timeline_fps]);
  const latestJobId =
    queuedJobId ?? shot.attempts.find((attempt) => attempt.job_id !== null)?.job_id ?? null;

  const approvedRevision =
    shot.composition_revisions.find(
      (composition) => composition.status === "approved" && composition.preview_artifact_id,
    ) ?? null;

  async function run(
    key: string,
    action: () => Promise<unknown>,
    after?: (result: unknown) => void,
  ): Promise<void> {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      const result = await action();
      after?.(result);
      onReload();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  function edit(revision: number): void {
    void run(`edit-${revision}`, () => api.composition(shot.id, revision), (result) =>
      setEditing(result as Composition),
    );
  }

  function render(revision: number): void {
    void run(
      `render-${revision}`,
      () => api.renderComposition(shot.id, revision),
      (result) =>
        setRendered((current) => ({
          ...current,
          [revision]: result as CompositionRender,
        })),
    );
  }

  function exportLayout(revision: number, size: number, mode: "crop" | "pad"): void {
    void run(
      `export-${revision}`,
      () => api.exportLayout(shot.id, revision, size, mode),
      (result) =>
        setExports((current) => ({
          ...current,
          [revision]: result as LayoutExport,
        })),
    );
  }

  function createKeyframe(): void {
    const revision = approvedRevision?.revision ?? null;
    void run(
      "keyframe",
      () => api.keyframe(shot.id, revision),
      (result) => {
        const keyframe = result as { attempt_id: string; composition_revision: number };
        setNotice(
          `Создан keyframe из ревизии ${keyframe.composition_revision}. Сделайте его стартовым.`,
        );
      },
    );
  }

  function parseSeed(): number | null | "invalid" {
    const value = seedText.trim();
    if (value === "") return null;
    if (!/^\d+$/.test(value)) return "invalid";
    const parsed = Number(value);
    return parsed <= 2 ** 31 - 1 ? parsed : "invalid";
  }

  function savePrompt(): void {
    if (promptText.trim() === "") {
      setPromptError("Промпт не может быть пустым");
      return;
    }
    setPromptError(null);
    void run(
      "prompt",
      () =>
        api.createPrompt(shot.id, {
          prompt: promptText.trim(),
          negative_prompt:
            negativePrompt.trim() === "" ? null : negativePrompt.trim(),
        }),
      (result) => {
        const revision = result as { version: number; prompt: string };
        setPromptText(revision.prompt);
        setNotice(`Создана версия промпта v${revision.version}`);
      },
    );
  }

  function saveShotSettings(event: React.FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const frames = framesText.trim() === "" ? null : Number(framesText);
    const fps = fpsText.trim() === "" ? null : Number(fpsText);
    if (frames !== null && (!Number.isInteger(frames) || frames <= 0)) {
      setShotEditError("Кадры должны быть целым положительным числом");
      return;
    }
    if (fps !== null && (!Number.isFinite(fps) || fps <= 0)) {
      setShotEditError("FPS должен быть положительным числом");
      return;
    }
    setShotEditError(null);
    void run(
      "shot-settings",
      () =>
        api.updateShot(shot.id, {
          target_duration_frames: frames,
          timeline_fps: fps,
        }),
      () => setNotice("Параметры шота сохранены"),
    );
  }

  function queueRender(preview = false): void {
    const seed = parseSeed();
    if (seed === "invalid") {
      setError("Seed должен быть целым числом 0…2147483647 или пустым (авто).");
      return;
    }
    const audioValue = audioStartText.trim().replace(",", ".");
    const audioStart = audioValue === "" ? null : Number(audioValue);
    if (audioStart !== null && (!Number.isFinite(audioStart) || audioStart < 0)) {
      setError("Старт звука — число секунд ≥ 0 или пусто.");
      return;
    }
    void run("queue", () => api.renderShot(shot.id, preview, seed, audioStart), (result) => {
      const queued = result as RenderQueued;
      setQueuedJobId(queued.job_id);
      const parts = [
        preview
          ? `Preview поставлен в очередь: job ${queued.job_id} (73 кадра)`
          : `Рендер поставлен в очередь: job ${queued.job_id}`,
      ];
      if (typeof queued.seed === "number") parts.push(`seed ${queued.seed}`);
      if (typeof queued.prompt_revision_version === "number") {
        parts.push(`prompt v${queued.prompt_revision_version}`);
      }
      setNotice(parts.join(" · "));
    });
  }

  function reviewAttempt(attemptId: string, decision: "approve" | "reject"): void {
    if (decision === "reject" && !window.confirm("Отклонить попытку? Утверждённый указатель будет снят.")) {
      return;
    }
    if (
      decision === "approve" &&
      shot.approved_attempt_id !== null &&
      shot.approved_attempt_id !== attemptId &&
      !window.confirm("Заменить утверждённую попытку? Старая останется в истории.")
    ) {
      return;
    }
    void run(`${decision}-${attemptId}`, () =>
      decision === "approve"
        ? api.approveAttempt(shot.id, attemptId)
        : api.rejectAttempt(shot.id, attemptId),
    );
  }

  return (
    <section className="page">
      <a className="back" href="#/shots">
        ← К шотам
      </a>

      <header className="page__head">
        <div>
          <h1>Шот {shot.sequence_no}</h1>
          <p className="muted">
            {shot.target_duration_frames === null
              ? "длительность не задана"
              : `${shot.target_duration_frames} кадров`}
            {shot.timeline_fps !== null && ` · ${shot.timeline_fps} fps`}
          </p>
        </div>
        <StatusBadge status={shot.status} />
      </header>

      <ShotWorkspaceNav
        shot={shot}
        scenes={sceneShots.state.status === "ready" ? sceneShots.state.data : []}
      />
      <ShotTakesStrip shot={shot} />

      {error !== null && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}

      {notice !== null && <p className="notice">{notice}</p>}

      <form className="panel" id="shot-render" onSubmit={saveShotSettings}>
        <h2>Параметры шота</h2>
        <div className="form-row">
          <label className="field">
            <span>Кадры</span>
            <input value={framesText} inputMode="numeric" placeholder="напр. 193" onChange={(event) => setFramesText(event.target.value)} />
          </label>
          <label className="field">
            <span>FPS</span>
            <input value={fpsText} inputMode="decimal" placeholder="напр. 24" onChange={(event) => setFpsText(event.target.value)} />
          </label>
          <button className="button" type="submit" disabled={busy !== null}>
            {busy === "shot-settings" ? "…" : "Сохранить"}
          </button>
        </div>
        {shotEditError !== null && <p className="alert" role="alert">{shotEditError}</p>}
      </form>

      <section className="panel" id="shot-prompt">
        <div className="panel__head">
          <h2>Промпт</h2>
          <span className={shot.render_ready ? "badge badge--ok" : "badge"}>
            {shot.render_ready ? "render-ready" : "не готов"}
          </span>
        </div>
        {shot.render_blockers.length > 0 && (
          <p className="warn">Не хватает: {shot.render_blockers.join(", ")}</p>
        )}
        <label className="field">
          <span>Текущая версия {shot.current_prompt === null ? "—" : `v${shot.current_prompt.version}`}</span>
          <textarea
            rows={4}
            value={promptText}
            onChange={(event) => setPromptText(event.target.value)}
            placeholder="motion prompt"
          />
        </label>
        <label className="field">
          <span>Negative prompt (необязательно)</span>
          <textarea
            rows={2}
            value={negativePrompt}
            onChange={(event) => setNegativePrompt(event.target.value)}
          />
        </label>
        <div className="actions">
          <button className="button button--ok" type="button" disabled={busy !== null} onClick={savePrompt}>
            {busy === "prompt" ? "…" : "Новая версия промпта"}
          </button>
        </div>
        {promptError !== null && <p className="alert" role="alert">{promptError}</p>}
        {shot.prompt_revisions.length > 0 && (
          <details>
            <summary className="muted">История версий ({shot.prompt_revisions.length})</summary>
            <ul className="list">
              {shot.prompt_revisions.map((revision) => (
                <li key={revision.id} className="list__item">
                  <div className="list__main">
                    <strong>v{revision.version}{revision.current ? " · текущая" : ""}</strong>
                    <span className="muted">{revision.prompt}</span>
                  </div>
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <section className="panel" id="shot-frame">
        <div className="panel__head">
          <h2>Стартовый кадр</h2>
          {shot.start_keyframe_artifact_id !== null && (
            <span className="badge badge--ok">подтверждён</span>
          )}
        </div>

        <div className="shot-keyframe">
          {shot.start_keyframe_content_url === null ? (
            <div className="composition__empty">Стартовый кадр не выбран</div>
          ) : (
            <img
              className="composition__image"
              src={shot.start_keyframe_content_url}
              alt="Стартовый кадр шота"
            />
          )}

          <div className="shot-keyframe__meta">
            <p className="muted">
              {approvedRevision === null
                ? "Нет утверждённой ревизии композиции с предпросмотром."
                : `Утверждена ревизия ${approvedRevision.revision}.`}
            </p>
            {approvedRevision?.layout_mockup === true && (
              <p className="warn">
                Утверждённая композиция помечена как layout mockup: непрозрачный персонаж
                закрывает фон. Это не финальный keyframe — нужен отдельный matting.
              </p>
            )}
            <label className="field">
              <span>Seed (необязательно)</span>
              <input
                type="text"
                inputMode="numeric"
                placeholder="авто"
                value={seedText}
                onChange={(event) => setSeedText(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Под звук проекта (a2v): старт в треке, с</span>
              <input
                type="text"
                inputMode="decimal"
                placeholder="без звука"
                value={audioStartText}
                onChange={(event) => setAudioStartText(event.target.value)}
              />
            </label>
            <div className="reference__actions">
              <button
                type="button"
                className="button button--small"
                disabled={busy !== null || approvedRevision === null}
                onClick={createKeyframe}
              >
                {busy === "keyframe" ? "…" : "Создать keyframe"}
              </button>
              <button
                type="button"
                className="button button--small button--ok"
                disabled={busy !== null || !shot.render_ready}
                onClick={() => queueRender()}
              >
                {busy === "queue" ? "…" : "Запустить рендер"}
              </button>
              <button
                type="button"
                className="button button--small"
                disabled={busy !== null || !shot.render_ready}
                onClick={() => queueRender(true)}
                title="73 кадра при том же разрешении, seed и workflow"
              >
                Preview (73 кадра)
              </button>
            </div>
            {shot.start_keyframe_artifact_id === null && (
              <p className="muted">
                Рендер видео недоступен: сначала подтвердите стартовый кадр.
              </p>
            )}
            <p className="muted">
              cfg_scale показывается как параметр провенанса; для distilled LTX он
              не является рабочим рычагом качества (аудит).
            </p>
          </div>
        </div>
      </section>

      <RefKeyframePanel shot={shot} assets={imageAssets} onChanged={onReload} />

      <section className="panel shot-lab-anchor" id="shot-lab">
        <div className="panel__head"><h2>Лаборатория β</h2><span className="badge">EXPERIMENTAL</span></div>
        <p className="muted">Talking Preview, continuation, scene plan и композиции. Логика не изменена; это вторичные инструменты.</p>
      </section>

      <ContinuationPanel shot={shot} onChanged={onReload} />

      {latestJobId !== null && (
        <JobProgress jobId={latestJobId} projectId={shot.project_id} onSettled={onReload} />
      )}

      <ShotReferences
        shotId={shot.id}
        links={shot.references}
        assets={availableAssets}
        onChanged={onReload}
      />

      <ReferencePicker
        projectId={shot.project_id}
        assets={imageAssets}
        onChanged={references.reload}
      />

      <MouthAnimationPanel shot={shot} onChanged={onReload} />

      <ScenePlanPanel shotId={shot.id} assets={availableAssets} onChanged={onReload} />

      {LIPSYNC_ENABLED && (
        <section className="panel">
          <div className="panel__head">
            <h2>Озвучка / Lip sync</h2>
            <span className="badge">движок не выбран</span>
          </div>
          <p className="muted">
            Интерфейс подготовлен, движок не подключён: нет MLX-совместимой модели с
            проверенной лицензией весов и голоса. Запрос к API отвечает кодом{" "}
            <code>lipsync_engine_not_selected</code>.
          </p>
          <div className="form-row">
            <label className="field field--grow">
              Реплика
              <textarea
                className="textarea"
                rows={2}
                disabled
                placeholder="текст реплики персонажа"
              />
            </label>
            <label className="field">
              Аудио
              <input type="file" accept="audio/*" disabled />
            </label>
            <label className="field">
              Персонаж
              <select disabled>
                <option>движок не выбран</option>
              </select>
            </label>
            <label className="field">
              Голос
              <select disabled>
                <option>движок не выбран</option>
              </select>
            </label>
          </div>
        </section>
      )}

      <section className="panel">
        <div className="panel__head">
          <h2>Композиции</h2>
          <button
            type="button"
            className="button button--small"
            disabled={busy !== null || availableAssets.length === 0}
            onClick={() => setEditing("new")}
          >
            Новая ревизия
          </button>
        </div>

        {editing !== null && (
          <CompositionEditor
            shotId={shot.id}
            composition={editing === "new" ? null : editing}
            assets={availableAssets}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              setEditing(null);
              onReload();
            }}
          />
        )}

        {shot.composition_revisions.length === 0 ? (
          <StateView
            kind="empty"
            title="Ревизий нет"
            message="Соберите композицию из утверждённых референсов персонажа и локации."
          />
        ) : (
          <div className="compositions">
            {shot.composition_revisions.map((composition) => (
              <CompositionPreview
                key={composition.revision}
                composition={composition}
                rendered={rendered[composition.revision] ?? null}
                exported={exports[composition.revision] ?? null}
                busy={busy !== null}
                onEdit={() => edit(composition.revision)}
                onRender={() => render(composition.revision)}
                onExport={(size, mode) => exportLayout(composition.revision, size, mode)}
                onApprove={() =>
                  void run(`approve-${composition.revision}`, () =>
                    api.approveComposition(shot.id, composition.revision),
                  )
                }
                onSupersede={() =>
                  void run(`supersede-${composition.revision}`, () =>
                    api.supersedeComposition(shot.id, composition.revision),
                  )
                }
              />
            ))}
          </div>
        )}
      </section>

      <section className="panel" id="shot-attempts">
        <div className="panel__head">
          <h2>Попытки</h2>
          <span className="muted">{shot.attempts.length}</span>
        </div>

        {shot.attempts.length === 0 ? (
          <p className="muted">Попыток ещё нет.</p>
        ) : (
          <ul className="list">
            {shot.attempts.map((attempt) => {
              const meta = attemptMeta(attempt);
              const isVideo = attempt.kind === "video";
              const preview = isPreviewAttempt(attempt);
              const reviewable = isVideo && attempt.status === "completed";
              const approved = shot.approved_attempt_id === attempt.id;
              return (
                <li key={attempt.id} className="list__item list__item--attempt">
                  {attempt.artifact_content_url !== null &&
                    (isVideo ? (
                      <video
                        className="attempt-video"
                        controls
                        preload="metadata"
                        src={attempt.artifact_content_url}
                      />
                    ) : (
                      <img
                        className="thumb"
                        src={attempt.artifact_content_url}
                        alt="Кадр попытки"
                      />
                    ))}
                  <div className="list__main">
                    <div className="list__meta">
                      <strong>{attempt.kind}</strong>
                      <StatusBadge status={attempt.status} />
                      {preview && <span className="badge">preview</span>}
                      {approved && <span className="badge badge--ok">утверждённый дубль</span>}
                      {attempt.composition_revision !== null && (
                        <span className="muted">ревизия {attempt.composition_revision}</span>
                      )}
                      {attempt.visual_plan_revision !== null && (
                        <span className="muted">план {attempt.visual_plan_revision}</span>
                      )}
                      {attempt.job_id !== null && (
                        <span className="muted mono">job {attempt.job_id.slice(0, 8)}</span>
                      )}
                    </div>
                    <span className="muted">
                      {new Date(attempt.created_at).toLocaleString()}
                    </span>
                    {meta.summary.length > 0 && (
                      <span className="muted mono">{meta.summary.join(" · ")}</span>
                    )}
                    {meta.parameters.length > 0 && (
                      <span className="attempt__params mono muted">
                        {meta.parameters.join(" · ")}
                      </span>
                    )}
                  </div>
                  {reviewable && (
                    <div className="list__actions">
                      {!preview && (
                        <button
                          type="button"
                          className="button button--small button--ok"
                          disabled={busy !== null || (approved && shot.status === "approved")}
                          onClick={() => reviewAttempt(attempt.id, "approve")}
                        >
                          {approved && shot.status === "approved" ? "Утверждено" : "Утвердить"}
                        </button>
                      )}
                      <button
                        type="button"
                        className="button button--small button--danger"
                        disabled={busy !== null}
                        onClick={() => reviewAttempt(attempt.id, "reject")}
                      >
                        Отклонить
                      </button>
                    </div>
                  )}
                  {attempt.kind === "keyframe" && attempt.status === "completed" && (
                    <button
                      type="button"
                      className="button button--small"
                      disabled={
                        busy !== null || shot.start_keyframe_attempt_id === attempt.id
                      }
                      onClick={() =>
                        void run(`promote-${attempt.id}`, () =>
                          api.promoteKeyframe(shot.id, attempt.id),
                        )
                      }
                    >
                      Сделать стартовым
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </section>
  );
}


function ShotWorkspaceNav({ shot, scenes }: { shot: ShotDetail; scenes: import("../api/types").SceneSummary[] }) {
  const scene = scenes.find((item) => item.id === shot.scene_id);
  const items = scene?.shots ?? [];
  const tabs = [
    { id: "shot-prompt", label: "Промпт" },
    { id: "shot-frame", label: "Стартовый кадр" },
    { id: "shot-render", label: "Рендер" },
    { id: "shot-lab", label: "Лаборатория β" },
    { id: "shot-attempts", label: "Дубли" },
  ];
  function scrollTo(id: string): void {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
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
        {tabs.map((tab) => <button key={tab.id} type="button" className="shot-tab" onClick={() => scrollTo(tab.id)}>{tab.label}</button>)}
      </nav>
    </div>
  );
}


function ShotTakesStrip({ shot }: { shot: ShotDetail }) {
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
