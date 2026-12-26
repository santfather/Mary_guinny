import { useEffect, useRef, useState } from "react";
import type { ChangeEvent } from "react";

import { api } from "../api/client";
import type { ExportFrame, ExportResult, ProjectAudio, Timeline } from "../api/types";
import { StateView } from "../components/StateView";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";
import { useToast } from "../ui/Toast";
import { frameDuration, validateTrim } from "../trim";
import { AudioSections } from "../ui/AudioSections";

interface Candidate {
  shotId: string;
  attemptId: string;
  sceneNo: number;
  shotNo: number;
  durationS: number | null;
  seed: number | null;
  artifactUrl: string | null;
}

/** Шоты с утверждённым дублем в порядке сцен и шотов. */
async function loadCandidates(projectId: string): Promise<Candidate[]> {
  const scenes = await api.scenes(projectId);
  const approved = scenes.flatMap((scene) =>
    scene.shots
      .filter((shot) => shot.approved_attempt_id !== null)
      .map((shot) => ({ sceneNo: scene.sequence_no, shot })),
  );
  const details = await Promise.all(approved.map(({ shot }) => api.shot(shot.id)));
  return approved.flatMap(({ sceneNo, shot }, index) => {
    const attempt = details[index].attempts.find(
      (item) => item.id === shot.approved_attempt_id,
    );
    if (attempt === undefined || attempt.artifact_content_url === null) return [];
    return [
      {
        shotId: shot.id,
        attemptId: attempt.id,
        sceneNo,
        shotNo: shot.sequence_no,
        durationS: attempt.duration_s,
        seed: attempt.seed,
        artifactUrl: attempt.artifact_content_url,
      },
    ];
  });
}

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`;
}

/** Сборка вертикального MP4 из утверждённых попыток (WP-M2). */
export function ExportPage({ projectId }: { projectId: string }) {
  const candidates = useAsync(() => loadCandidates(projectId), [projectId]);
  const exportsList = useAsync(() => api.exports(projectId), [projectId]);
  const timeline = useAsync<Timeline>(() => api.projectTimeline(projectId), [projectId]);

  const [selected, setSelected] = useState<string[]>([]);
  const [initialized, setInitialized] = useState(false);
  const [audio, setAudio] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExportResult | null>(null);
  const [fpsPolicy, setFpsPolicy] = useState<"24" | "30" | "source">("24");
  const [frame, setFrame] = useState<ExportFrame>("1080x1920");
  const [audioStart, setAudioStart] = useState(0);
  const [projectTrack, setProjectTrack] = useState<ProjectAudio | null>(null);
  const [trims, setTrims] = useState<Record<string, { start: number; end: number }>>({});
  const [drag, setDrag] = useState<{ shotId: string; edge: "start" | "end"; x: number; start: number; end: number; duration: number } | null>(null);
  const timelineRef = useRef<HTMLDivElement>(null);
  const toast = useToast();

  const data = candidates.state.status === "ready" ? candidates.state.data : [];

  useEffect(() => {
    setInitialized(false);
    setSelected([]);
    setTrims({});
    setAudio(null);
    setResult(null);
    setProjectTrack(null);
    let active = true;
    api.projectAudio(projectId).then(
      (track) => {
        if (active) setProjectTrack(track);
      },
      () => {
        if (active) setProjectTrack(null);
      },
    );
    return () => {
      active = false;
    };
  }, [projectId]);

  useEffect(() => {
    if (initialized || candidates.state.status !== "ready") return;
    setSelected(candidates.state.data.map((item) => item.shotId));
    setTrims(Object.fromEntries(candidates.state.data.map((item) => [item.shotId, { start: 0, end: item.durationS ?? 0 }])));
    setInitialized(true);
  }, [initialized, candidates.state]);

  useEffect(() => {
    if (drag === null) return;
    const onMove = (event: PointerEvent) => {
      const width = timelineRef.current?.getBoundingClientRect().width ?? 1;
      const total = data.reduce((sum, item) => sum + (item.durationS ?? 0), 0) || 1;
      const delta = ((event.clientX - drag.x) / width) * total;
      const value = Math.max(0, Math.min(drag.duration, (drag.edge === "start" ? drag.start : drag.end) + delta));
      setTrims((current) => ({
        ...current,
        [drag.shotId]: drag.edge === "start" ? { ...current[drag.shotId], start: value, end: drag.end } : { ...current[drag.shotId], start: drag.start, end: value },
      }));
    };
    const onUp = () => setDrag(null);
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => { window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", onUp); };
  }, [drag, data]);

  function toggle(shotId: string): void {
    setSelected((current) =>
      current.includes(shotId)
        ? current.filter((value) => value !== shotId)
        : [...current, shotId],
    );
  }

  async function pickAudio(event: ChangeEvent<HTMLInputElement>): Promise<void> {
    const file = event.target.files?.[0];
    if (file === undefined) return;
    setBusy(true);
    setError(null);
    try {
      const artifact = await api.uploadArtifact(file, "export_audio");
      setAudio({ id: artifact.id, name: file.name });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
      event.target.value = "";
    }
  }

  async function build(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      const invalid = data.filter((item) => selected.includes(item.shotId)).find((item) => {
        const trim = trims[item.shotId] ?? { start: 0, end: item.durationS ?? 0 };
        return validateTrim(trim.start, trim.end, item.durationS, frameDuration(fpsPolicy)) !== null;
      });
      if (invalid !== undefined) { setError("Исправьте trim: " + (validateTrim(trims[invalid.shotId]?.start ?? 0, trims[invalid.shotId]?.end ?? 0, invalid.durationS, frameDuration(fpsPolicy)) ?? "")); return; }
      const clips = data
        .filter((item) => selected.includes(item.shotId))
        .map((item) => {
          const trim = trims[item.shotId];
          const start = trim?.start ?? 0;
          const end = trim?.end ?? (item.durationS ?? 0);
          return {
            shot_id: item.shotId,
            attempt_id: item.attemptId,
            ...(start > 0 ? { trim_start_s: start } : {}),
            ...(end > 0 && (item.durationS === null || end < item.durationS) ? { trim_end_s: end } : {}),
          };
        });
      const created = await api.createExport(projectId, {
        clips,
        audio_artifact_id: audio?.id,
        fps_policy: fpsPolicy,
        frame,
        ...(audio !== null && audioStart > 0 ? { audio_start_s: audioStart } : {}),
      });
      setResult(created);
      toast.push({ tone: "ok", title: "Экспорт готов" });
      exportsList.reload();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  if (candidates.state.status === "loading" || exportsList.state.status === "loading") {
    return <StateView kind="loading" title="Загрузка данных для сборки" />;
  }
  if (candidates.state.status === "error") {
    return (
      <StateView
        kind="error"
        title="Не удалось загрузить шоты"
        message={candidates.state.error.message}
        onRetry={candidates.reload}
      />
    );
  }

  const ordered = data.filter((item) => selected.includes(item.shotId));
  const totalSeconds = ordered.reduce((sum, item) => {
    const trim = trims[item.shotId];
    if (trim === undefined) return sum + (item.durationS ?? 0);
    return sum + Math.max(0, trim.end - trim.start);
  }, 0);
  const exports = exportsList.state.status === "ready" ? exportsList.state.data : [];
  const trimError = ordered.map((item) => {
    const trim = trims[item.shotId] ?? { start: 0, end: item.durationS ?? 0 };
    return validateTrim(trim.start, trim.end, item.durationS, frameDuration(fpsPolicy));
  }).find((message): message is string => message !== null) ?? null;

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Сборка</h1>
          <p className="muted">
            MP4 из утверждённых дублей: вертикальный 1080×1920 или горизонтальный 16:9. FPS выбирается явно:
            24, 30 или source (native FPS первого клипа, fallback 24). Исходные ролики
            не изменяются; каждый клип вписывается в кадр без растяжения.
          </p>
        </div>
      </header>

      <section className="panel">
        <div className="panel__head">
          <h2>FPS и клипы</h2>
          <label className="field field--inline">
            <span>FPS</span>
            <select value={fpsPolicy} onChange={(event) => setFpsPolicy(event.target.value as "24" | "30" | "source")}>
              <option value="24">24</option>
              <option value="30">30</option>
              <option value="source">source (из клипа)</option>
            </select>
          </label>
          <label className="field field--inline">
            <span>Кадр</span>
            <select value={frame} onChange={(event) => setFrame(event.target.value as ExportFrame)}>
              <option value="1080x1920">9:16 · 1080×1920</option>
              <option value="1920x1080">16:9 · 1920×1080</option>
              <option value="1280x720">16:9 · 1280×720</option>
            </select>
          </label>
          {audio !== null && (
            <label className="field field--inline">
              <span>Трек с, с</span>
              <input type="number" min={0} step={0.01} value={audioStart} onChange={(event) => setAudioStart(Math.max(0, Number(event.target.value) || 0))} />
            </label>
          )}
          <span className="muted">
            выбрано {ordered.length} из {data.length}
          </span>
        </div>
        {data.length === 0 ? (
          <div className="empty-with-action">
            <StateView kind="empty" title="Нет утверждённых дублей" message="Утвердите видео на странице шота — здесь появится клип." />
            <a className="button button--small" href="#/attempts">К дублям</a>
          </div>
        ) : (
          <div className="export-editor">
            {ordered[0]?.artifactUrl !== undefined && ordered[0]?.artifactUrl !== null && (
              <video className="export-preview" src={ordered[0].artifactUrl} controls preload="metadata" />
            )}
            <div className="export-timeline-wrap">
              <div className="export-ruler" aria-hidden="true">
                {Array.from({ length: Math.ceil(totalSeconds) + 1 }, (_, second) => (
                  <span key={second} className={second % 5 === 0 ? "is-major" : ""} style={{ left: `${(second / Math.max(totalSeconds, 1)) * 100}%` }}>{second % 5 === 0 ? `${second}s` : ""}</span>
                ))}
              </div>
              <div className="export-timeline" role="list" aria-label="Дорожка видео" ref={timelineRef}>
                {data.map((item) => {
                  const active = selected.includes(item.shotId);
                  const trim = trims[item.shotId] ?? { start: 0, end: item.durationS ?? 3 };
                  const duration = Math.max(0.1, trim.end - trim.start);
                  const total = item.durationS ?? Math.max(trim.end, 1);
                  return (
                    <div
                      key={item.shotId}
                      className={`export-clip ${active ? "is-active" : ""}`}
                      style={{ flexGrow: Math.max(1, duration) }}
                      role="button"
                      tabIndex={0}
                      aria-pressed={active}
                      onClick={() => toggle(item.shotId)}
                      onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") toggle(item.shotId); }}
                      title={`Сцена ${item.sceneNo} · шот ${item.shotNo}`}
                    >
                      <span className="export-clip__trimmed" style={{ left: `${(trim.start / total) * 100}%`, right: `${Math.max(0, ((total - trim.end) / total) * 100)}%` }} />
                      <button type="button" className="export-clip__handle export-clip__handle--start" aria-label="Изменить начало" onPointerDown={(event) => { event.stopPropagation(); setDrag({ shotId: item.shotId, edge: "start", x: event.clientX, start: trim.start, end: trim.end, duration: total }); }} />
                      <button type="button" className="export-clip__handle export-clip__handle--end" aria-label="Изменить конец" onPointerDown={(event) => { event.stopPropagation(); setDrag({ shotId: item.shotId, edge: "end", x: event.clientX, start: trim.start, end: trim.end, duration: total }); }} />
                      <span>{String(item.shotNo).padStart(2, "0")}</span>
                      <small>{duration.toFixed(1)} с</small>
                    </div>
                  );
                })}
              </div>
            </div>
            {timeline.state.status === "ready" && <AudioSections timeline={timeline.state.data} />}
            <div className="export-trims">
              {data.filter((item) => selected.includes(item.shotId)).map((item) => {
                const trim = trims[item.shotId] ?? { start: 0, end: item.durationS ?? 0 };
                return (
                  <div className="export-trim" key={item.shotId}>
                    <span>Сцена {item.sceneNo} · шот {item.shotNo}</span>
                    <label>Начало <input type="number" min={0} step={frameDuration(fpsPolicy)} value={trim.start} onChange={(event) => setTrims((current) => ({ ...current, [item.shotId]: { ...trim, start: Math.max(0, Number(event.target.value)) } }))} /></label>
                    <label>Конец <input type="number" min={0} step={frameDuration(fpsPolicy)} value={trim.end} onChange={(event) => setTrims((current) => ({ ...current, [item.shotId]: { ...trim, end: Math.max(0, Number(event.target.value)) } }))} /></label>
                    <a className="ms-link-button" href={`#/shots/${item.shotId}`}>к шоту</a>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Звук</h2>
        <p className="muted">
          Без файла сохраняется звук клипов (у клипов без аудио — тишина). Загруженная
          дорожка заменяет звук целиком и обрезается по длине видео.
        </p>
        <div className="form-row">
          <label className="field field--grow dropzone">
            <span>Музыкальная дорожка</span>
            <input type="file" accept="audio/*" onChange={(event) => void pickAudio(event)} />
          </label>
          {audio !== null && (
            <div className="list__actions">
              <span className="muted">{audio.name}</span>
              <Button type="button" variant="ghost" onClick={() => setAudio(null)}>
                Убрать
              </Button>
            </div>
          )}
          {projectTrack !== null && audio?.id !== projectTrack.artifact_id && (
            <Button
              type="button"
              variant="secondary" size="sm"
              onClick={() => setAudio({ id: projectTrack.artifact_id, name: "аудио проекта" })}
            >
              Использовать аудио проекта
            </Button>
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel__head">
          <h2>Собрать</h2>
          <span className="muted">
            {ordered.length} клип(ов) · ≈ {totalSeconds.toFixed(1)} с
          </span>
        </div>
        <div className="actions">
          <Button variant="primary" loading={busy} disabled={ordered.length === 0 || trimError !== null} onClick={() => void build()}>
            Собрать MP4
          </Button>
        </div>
        {trimError !== null && <p className="alert" role="alert">{trimError}</p>}
        {error !== null && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
        {result !== null && (
          <div className="list__item list__item--attempt">
            <div className="list__main">
              <strong>Готовый ролик</strong>
              <span className="muted">
                {result.width}×{result.height} · {result.fps} fps ·{" "}
                {result.duration_s.toFixed(2)} с · {formatBytes(result.bytes)} ·{" "}
                {result.clip_count} клип(ов)
              </span>
              <span className="muted mono">sha256 {result.sha256.slice(0, 12)}…</span>
              {result.audio_artifact_id !== null && (
                <span className="muted">внешняя звуковая дорожка</span>
              )}
            </div>
            <video className="attempt-video" controls preload="metadata" src={result.content_url} />
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Экспорты проекта</h2>
        {exports.length === 0 ? (
          <p className="muted">Пока ничего не собрано.</p>
        ) : (
          <ul className="list">
            {exports.map((item) => (
              <li key={item.artifact_id} className="list__item list__item--attempt">
                <div className="list__main">
                  <strong>
                    {item.width}×{item.height} · {item.clip_count} клип(ов)
                  </strong>
                  <span className="muted">
                    {item.duration_s.toFixed(2)} с · {formatBytes(item.bytes)} ·{" "}
                    {new Date(item.created_at).toLocaleString("ru-RU")}
                  </span>
                  <span className="muted mono">sha256 {item.sha256.slice(0, 12)}…</span>
                </div>
                <video className="attempt-video" controls preload="metadata" src={item.content_url} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
