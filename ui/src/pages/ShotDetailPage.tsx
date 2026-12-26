import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import { BLOCKOUT_WORKFLOW, matchesShot, type BlockoutList } from "../blockout";
import { attemptMeta, isPreviewAttempt } from "../attemptMeta";
import type {
  Composition,
  CompositionRender,
  LayoutExport,
  ReferenceAsset,
  RenderQueued,
  ShotDetail,
} from "../api/types";
import { BlockoutPanel } from "../components/BlockoutPanel";
import { PoseCheck } from "../components/PoseCheck";
import { CompositionEditor } from "../components/CompositionEditor";
import { CompositionPreview } from "../components/CompositionPreview";
import { ContinuationPanel } from "../components/ContinuationPanel";
import { JobProgress } from "../components/JobProgress";
import { MouthAnimationPanel } from "../components/MouthAnimationPanel";
import { ReferencePicker } from "../components/ReferencePicker";
import { ScenePlanPanel } from "../components/ScenePlanPanel";
import { ShotReferences } from "../components/ShotReferences";
import { RefKeyframePanel } from "../components/RefKeyframePanel";
import { endKeyframes, isEndKeyframe } from "../refKeyframe";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../ui/Button";
import { useToast } from "../ui/Toast";
import { SHOT_TABS, ShotRail, ShotStage, ShotTabs, ShotTakesStrip, type ShotTab } from "../shot/ShotWorkspace";
import { useAsync } from "../hooks/useAsync";
import { useHotkeys } from "../hooks/useHotkeys";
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

export function ShotDetailPage({ shotId, initialTab }: { shotId: string; initialTab?: string }) {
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
  return <ShotDetailBody key={shot.id} shot={shot} onReload={detail.reload} initialTab={initialTab} />;
}

function ShotDetailBody({ shot, onReload, initialTab }: { shot: ShotDetail; onReload: () => void; initialTab?: string }) {
  const references = useAsync(
    () => api.projectReferences(shot.project_id),
    [shot.project_id],
  );
  const sceneShots = useAsync(
    () => api.scenes(shot.project_id),
    [shot.project_id],
  );
  const blockouts = useAsync(() => api.blockouts(shot.id), [shot.id]);
  // Снимок списка: панель не размонтируется на время перезагрузки и не теряет расстановку.
  const [blockoutList, setBlockoutList] = useState<BlockoutList | null>(null);
  useEffect(() => {
    if (blockouts.state.status === "ready") setBlockoutList(blockouts.state.data);
  }, [blockouts.state]);
  const blockoutItems = blockoutList?.items ?? [];
  // §4.37: рендер по черновику; пусто — обычный I2V.
  const [blockoutId, setBlockoutId] = useState("");
  // §4.38: второй якорь рендера. "auto" — свежий конечный кадр (стандарт для шотов с лицами).
  const endFrames = endKeyframes(shot.attempts);
  const [endChoice, setEndChoice] = useState<string>("auto");
  const endKeyframeId =
    endChoice === "auto" ? (endFrames[0]?.id ?? null) : endChoice === "" ? null : endChoice;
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
  const validTab = SHOT_TABS.some((item) => item.id === initialTab) ? (initialTab as ShotTab) : "render";
  const [tab, setTab] = useState<ShotTab>(validTab);
  const toast = useToast();
  const [visited, setVisited] = useState<Set<ShotTab>>(() => new Set([validTab]));
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [stageMode, setStageMode] = useState<"single" | "compare">("single");
  const stageVideoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    const next = SHOT_TABS.some((item) => item.id === initialTab) ? (initialTab as ShotTab) : "render";
    setTab(next);
    setVisited((current) => new Set(current).add(next));
  }, [initialTab]);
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
    queuedJobId ?? shot.attempts.find((attempt) => attempt.job_id !== null && attempt.workflow_version !== BLOCKOUT_WORKFLOW)?.job_id ?? null;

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
      toast.push({ tone: "ok", title: `Создана версия промпта v${revision.version}` });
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
      () => { setNotice("Параметры шота сохранены"); toast.push({ tone: "ok", title: "Параметры шота сохранены" }); },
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
    if (audioStart !== null && blockoutId !== "") {
      setError("Черновик и звук проекта вместе не работают: оставь что-то одно.");
      return;
    }
    // a2v не берёт конечный кадр: под звук рендерим без него.
    const endId = audioStart === null && !preview ? endKeyframeId : null;
    void run("queue", () => api.renderShot(shot.id, preview, seed, audioStart, blockoutId || null, endId), (result) => {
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

  const sceneList = sceneShots.state.status === "ready" ? sceneShots.state.data : [];
  const sceneShotList = sceneList.find((scene) => scene.id === shot.scene_id)?.shots ?? [];
  const selectedAttempts = selectedIds
    .map((id) => shot.attempts.find((attempt) => attempt.id === id))
    .filter((attempt): attempt is NonNullable<typeof attempt> => attempt !== undefined);
  const selectedAttempt = selectedAttempts[0] ?? null;
  const compareAttempts = selectedAttempts.length >= 2 ? selectedAttempts.slice(0, 2) : [];

  function openTab(next: ShotTab): void {
    setTab(next);
    setVisited((current) => new Set(current).add(next));
    const suffix = next === "render" ? "" : `?tab=${next}`;
    window.history.replaceState(null, "", `#/shots/${shot.id}${suffix}`);
  }

  function goShot(delta: number): void {
    if (sceneShotList.length === 0) return;
    const currentIndex = sceneShotList.findIndex((item) => item.id === shot.id);
    const next = sceneShotList[currentIndex + delta];
    if (next !== undefined) window.location.hash = `#/shots/${next.id}`;
  }

  function selectTake(attempt: NonNullable<(typeof shot.attempts)[number]>, shift: boolean): void {
    let next: string[];
    if (shift) {
      next = selectedIds.includes(attempt.id)
        ? selectedIds.filter((id) => id !== attempt.id)
        : [...selectedIds, attempt.id].slice(-2);
    } else {
      next = [attempt.id];
    }
    setSelectedIds(next);
    if (next.length < 2) setStageMode("single");
  }

  function toggleStage(): void {
    const video = stageVideoRef.current;
    if (video === null) return;
    if (video.paused) void video.play();
    else video.pause();
  }

  useHotkeys({
    "1": () => openTab("prompt"),
    "2": () => openTab("frame"),
    "3": () => openTab("render"),
    "4": () => openTab("refs"),
    "5": () => openTab("takes"),
    "6": () => openTab("lab"),
    "7": () => openTab("draft"),
    "j": () => goShot(-1),
    "k": () => goShot(1),
    " ": toggleStage,
    "a": () => { if (selectedAttempt !== null) reviewAttempt(selectedAttempt.id, "approve"); },
    "x": () => { if (selectedAttempt !== null) reviewAttempt(selectedAttempt.id, "reject"); },
  });

  return (
    <section className="page shot-page" data-active-tab={tab}>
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
        <div className="shot-head__right">
          <div className="shot-head__nav" aria-label="Переключение шотов">
            <button type="button" className="ms-icon-button" onClick={() => goShot(-1)} disabled={sceneShotList.findIndex((item) => item.id === shot.id) <= 0} aria-label="Предыдущий шот">←</button>
            <button type="button" className="ms-icon-button" onClick={() => goShot(1)} disabled={sceneShotList.findIndex((item) => item.id === shot.id) >= sceneShotList.length - 1} aria-label="Следующий шот">→</button>
          </div>
          <StatusBadge status={shot.status} />
        </div>
      </header>

      <div className="shot-workspace">
        <ShotRail shot={shot} scenes={sceneList} />
        <div className="shot-center">
          {compareAttempts.length === 2 && (
            <div className="shot-stage-toggle" role="group" aria-label="Режим сцены">
              <button type="button" className={stageMode === "single" ? "is-active" : ""} onClick={() => setStageMode("single")}>Дубль</button>
              <button type="button" className={stageMode === "compare" ? "is-active" : ""} onClick={() => setStageMode("compare")}>Сравнить</button>
            </div>
          )}
          <ShotStage shot={shot} selected={selectedAttempt} compare={compareAttempts} mode={stageMode} videoRef={stageVideoRef} />
          <ShotTakesStrip shot={shot} selectedIds={selectedIds} onSelect={selectTake} />
        </div>
        <aside className="shot-inspector">
          <div className="shot-inspector__tabs"><ShotTabs tab={tab} onTab={openTab} /></div>
          <div className="shot-inspector__body">
            {error !== null && (
              <p className="alert" role="alert">
                {error}
              </p>
            )}

            {notice !== null && <p className="notice">{notice}</p>}

      <form className="panel shot-tab-panel" data-shot-tab="render" id="shot-render" onSubmit={saveShotSettings}>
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
          <Button variant="secondary" type="submit" disabled={busy !== null}>
            {busy === "shot-settings" ? "…" : "Сохранить"}
          </Button>
        </div>
        {shotEditError !== null && <p className="alert" role="alert">{shotEditError}</p>}
      </form>

      <section className="panel shot-tab-panel" data-shot-tab="prompt" id="shot-prompt">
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
          <Button variant="approve" type="button" disabled={busy !== null} onClick={savePrompt}>
            {busy === "prompt" ? "…" : "Новая версия промпта"}
          </Button>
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

      <section className="panel shot-tab-panel" data-shot-tab="frame" id="shot-frame">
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

            <div className="reference__actions">
              <Button
                type="button"
                variant="secondary" size="sm"
                disabled={busy !== null || approvedRevision === null}
                onClick={createKeyframe}
              >
                {busy === "keyframe" ? "…" : "Создать keyframe"}
              </Button>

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

      <div className="shot-tab-panel" data-shot-tab="frame"><RefKeyframePanel shot={shot} assets={imageAssets} onChanged={onReload} /></div>

      <section className="panel shot-lab-anchor shot-tab-panel" data-shot-tab="lab" id="shot-lab">
        <div className="panel__head"><h2>Лаборатория β</h2><span className="badge">EXPERIMENTAL</span></div>
        <p className="muted">Talking Preview, continuation, scene plan и композиции. Логика не изменена; это вторичные инструменты.</p>
      </section>

      {visited.has("lab") && <div className="shot-tab-panel" data-shot-tab="lab"><ContinuationPanel shot={shot} onChanged={onReload} /></div>}

      <section className="panel shot-tab-panel" data-shot-tab="render" id="shot-render-options">
        <div className="panel__head"><h2>Параметры рендера</h2><span className="muted">seed и звук</span></div>
        <label className="field">
          <span>Seed (необязательно)</span>
          <input type="text" inputMode="numeric" placeholder="авто" value={seedText} onChange={(event) => setSeedText(event.target.value)} />
        </label>
        <label className="field">
          <span>Под звук проекта (a2v): старт в треке, с</span>
          <input type="text" inputMode="decimal" placeholder="без звука" value={audioStartText} onChange={(event) => setAudioStartText(event.target.value)} />
        </label>
        {blockoutItems.length > 0 && (
          <label className="field">
            <span>Движение по черновику 3D</span>
            <select value={blockoutId} onChange={(event) => setBlockoutId(event.target.value)}>
              <option value="">без черновика</option>
              {blockoutItems.map((item) => (
                <option key={item.attempt_id} value={item.attempt_id} disabled={!matchesShot(item, shot)}>
                  {new Date(item.created_at).toLocaleString()}{matchesShot(item, shot) ? "" : " — устарел"}
                </option>
              ))}
            </select>
          </label>
        )}
        {endFrames.length > 0 && (
          <label className="field">
            <span>Конечный кадр (держит лица до конца шота)</span>
            <select value={endChoice} onChange={(event) => setEndChoice(event.target.value)}>
              <option value="auto">свежий: {new Date(endFrames[0].created_at).toLocaleString()}</option>
              {endFrames.slice(1).map((item) => (
                <option key={item.id} value={item.id}>
                  {new Date(item.created_at).toLocaleString()}
                </option>
              ))}
              <option value="">без конечного кадра</option>
            </select>
          </label>
        )}
        <p className="muted">
          Seed применяется к новой попытке; a2v берёт звук проекта с указанной секунды. Конечный
          кадр не идёт в preview и в рендер под звук.
        </p>
      </section>

      {latestJobId !== null && (
        <div className="shot-tab-panel" data-shot-tab="render"><JobProgress jobId={latestJobId} projectId={shot.project_id} onSettled={onReload} /></div>
      )}

      <div className="shot-tab-panel" data-shot-tab="refs">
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
      </div>

      {visited.has("draft") && (blockoutList !== null || blockouts.state.status === "error") && (
        <div className="shot-tab-panel" data-shot-tab="draft">
          {blockoutList !== null ? (
            <BlockoutPanel
              shot={shot}
              list={blockoutList}
              onRendered={blockouts.reload}
              onReferencesChanged={references.reload}
              onChanged={onReload}
            />
          ) : (
            <StateView kind="error" title="Не удалось загрузить черновики" onRetry={blockouts.reload} />
          )}
        </div>
      )}

      {visited.has("lab") && <div className="shot-tab-panel" data-shot-tab="lab"><MouthAnimationPanel shot={shot} onChanged={onReload} /></div>}

      {visited.has("lab") && <div className="shot-tab-panel" data-shot-tab="lab"><ScenePlanPanel shotId={shot.id} assets={availableAssets} onChanged={onReload} /></div>}

      {LIPSYNC_ENABLED && (
        <section className="panel shot-tab-panel" data-shot-tab="lab">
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

      <section className="panel shot-tab-panel" data-shot-tab="lab">
        <div className="panel__head">
          <h2>Композиции</h2>
          <Button
            type="button"
            variant="secondary" size="sm"
            disabled={busy !== null || availableAssets.length === 0}
            onClick={() => setEditing("new")}
          >
            Новая ревизия
          </Button>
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

      <section className="panel shot-tab-panel" data-shot-tab="takes" id="shot-attempts">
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
              const isBlockout = attempt.workflow_version === BLOCKOUT_WORKFLOW;
              const preview = isPreviewAttempt(attempt);
              const reviewable = isVideo && attempt.status === "completed";
              const approved = shot.approved_attempt_id === attempt.id;
              return (
                <li key={attempt.id} className="list__item list__item--attempt">
                  {attempt.artifact_content_url !== null &&
                    (isVideo || isBlockout ? (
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
                      <strong>
                        {isBlockout ? "черновик 3D" : isEndKeyframe(attempt) ? "конечный кадр" : attempt.kind}
                      </strong>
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
                    {reviewable && <PoseCheck shotId={shot.id} attemptId={attempt.id} />}
                  </div>
                  {reviewable && (
                    <div className="list__actions">
                      {!preview && (
                        <Button
                          type="button"
                          variant="approve" size="sm"
                          disabled={busy !== null || (approved && shot.status === "approved")}
                          onClick={() => reviewAttempt(attempt.id, "approve")}
                        >
                          {approved && shot.status === "approved" ? "Утверждено" : "Утвердить"}
                        </Button>
                      )}
                      <Button
                        type="button"
                        variant="danger" size="sm"
                        disabled={busy !== null}
                        onClick={() => reviewAttempt(attempt.id, "reject")}
                      >
                        Отклонить
                      </Button>
                    </div>
                  )}
                  {attempt.kind === "keyframe" && attempt.status === "completed" && !isEndKeyframe(attempt) && (
                    <Button
                      type="button"
                      variant="secondary" size="sm"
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
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
          </div>
          <div className="shot-actionbar">
            <span className={`ms-status ${shot.render_ready ? "ms-status--ok" : "ms-status--muted"}`}>{shot.render_ready ? "render-ready" : "не готов"}</span>
            <span className="muted">{shot.render_blockers.length > 0 ? `Не хватает: ${shot.render_blockers.join(", ")}` : "Все обязательные входы готовы"}</span>
            <Button variant="primary" loading={busy === "queue"} disabled={busy !== null || !shot.render_ready} onClick={() => { setTab("render"); queueRender(); }}>
              Запустить рендер
            </Button>
            <Button variant="secondary" loading={busy === "queue"} title="73 кадра при том же разрешении, seed и workflow" disabled={busy !== null || !shot.render_ready} onClick={() => { setTab("render"); queueRender(true); }}>
              Preview (73 кадра)
            </Button>
          </div>
        </aside>
      </div>
    </section>
  );
}

