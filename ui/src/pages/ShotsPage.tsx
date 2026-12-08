import { useState } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../errorMessage";

export function ShotsPage({ projectId }: { projectId: string }) {
  const scenes = useAsync(() => api.scenes(projectId), [projectId]);
  const runs = useAsync(() => api.seriesRuns(projectId), [projectId]);
  const [title, setTitle] = useState("");
  const [runTitle, setRunTitle] = useState("");
  const [selectedShotIds, setSelectedShotIds] = useState<string[]>([]);
  const [stopOnError, setStopOnError] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draftFrames, setDraftFrames] = useState<Record<string, string>>({});
  const [draftFps, setDraftFps] = useState<Record<string, string>>({});
  const [sceneTitles, setSceneTitles] = useState<Record<string, string>>({});

  async function run(action: () => Promise<unknown>): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      await action();
      scenes.reload();
      runs.reload();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  function addScene(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const value = title.trim();
    void run(async () => {
      await api.createScene(projectId, { title: value === "" ? null : value });
      setTitle("");
    });
  }

  const shotOptions =
    scenes.state.status === "ready"
      ? scenes.state.data.flatMap((scene) =>
          scene.shots.map((shot) => ({
            id: shot.id,
            label: `Сцена ${scene.sequence_no}${
              scene.title !== null ? ` · ${scene.title}` : ""
            } · шот ${shot.sequence_no}`,
          })),
        )
      : [];

  function addShot(sceneId: string): void {
    const rawFrames = (draftFrames[sceneId] ?? "").trim();
    const rawFps = (draftFps[sceneId] ?? "").trim();
    const frames = rawFrames === "" ? null : Number(rawFrames);
    const fps = rawFps === "" ? null : Number(rawFps);
    if (frames !== null && (!Number.isInteger(frames) || frames <= 0)) {
      setError("Кадры должны быть целым положительным числом");
      return;
    }
    if (fps !== null && (!Number.isFinite(fps) || fps <= 0)) {
      setError("FPS должен быть положительным числом");
      return;
    }
    void run(async () => {
      await api.createShot(sceneId, {
        target_duration_frames: frames,
        timeline_fps: fps,
      });
      setDraftFrames((current) => ({ ...current, [sceneId]: "" }));
      setDraftFps((current) => ({ ...current, [sceneId]: "" }));
    });
  }

  function renameScene(sceneId: string, fallback: string | null): void {
    const title = (sceneTitles[sceneId] ?? fallback ?? "").trim();
    void run(() => api.updateScene(sceneId, { title: title === "" ? null : title }));
  }

  function addRun(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void run(async () => {
      const created = await api.createSeriesRun(projectId, {
        title: runTitle.trim() === "" ? undefined : runTitle.trim(),
        shot_ids:
          selectedShotIds.length === 0 ? undefined : selectedShotIds,
        stop_on_error: stopOnError,
      });
      setRunTitle("");
      setSelectedShotIds([]);
      window.location.hash = `#/series/${created.run_id}`;
    });
  }

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Раскадровка</h1>
          <p className="muted">Сцены → шоты → стартовый кадр → рендер. Одна сцена читается как лента кадров.</p>
        </div>
      </header>

      <form className="panel" onSubmit={addScene}>
        <h2>Новая сцена</h2>
        <div className="form-row">
          <label className="field field--grow">
            <span>Название</span>
            <input
              type="text"
              value={title}
              placeholder="Сцена без названия"
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <button type="submit" className="button button--ok" disabled={busy}>
            {busy ? "…" : "Создать сцену"}
          </button>
        </div>
      </form>

      <form className="panel storyboard-run" onSubmit={addRun}>
        <h2>Прогон серии</h2>
        <p className="muted">
          Одна тяжёлая job за раз. Неготовые шоты попадают в прогон как пропущенные.
        </p>
        <div className="form-row">
          <label className="field field--grow">
            <span>Название прогона</span>
            <input
              type="text"
              value={runTitle}
              placeholder="NLB-single"
              onChange={(event) => setRunTitle(event.target.value)}
            />
          </label>
          <label className="field field--grow">
            <span>Шоты (ничего не выбрано — все)</span>
            <select
              multiple
              size={Math.min(8, Math.max(3, shotOptions.length))}
              value={selectedShotIds}
              onChange={(event) =>
                setSelectedShotIds(
                  Array.from(event.target.selectedOptions, (option) => option.value),
                )
              }
            >
              {shotOptions.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field field--inline">
            <input
              type="checkbox"
              checked={stopOnError}
              onChange={(event) => setStopOnError(event.target.checked)}
            />
            <span>Пауза при ошибке</span>
          </label>
          <button type="submit" className="button" disabled={busy}>
            {busy ? "…" : "Создать прогон"}
          </button>
        </div>

        {runs.state.status === "ready" && runs.state.data.length > 0 && (
          <ul className="list">
            {runs.state.data.map((item) => (
              <li key={item.run_id}>
                <a className="list__item" href={`#/series/${item.run_id}`}>
                  <div className="list__main">
                    <strong>{item.title ?? `Прогон ${item.run_id.slice(0, 8)}`}</strong>
                    <span className="muted">
                      {item.total_items} шотов ·{" "}
                      {new Date(item.created_at).toLocaleString("ru-RU")}
                    </span>
                  </div>
                  <StatusBadge status={item.status} />
                </a>
              </li>
            ))}
          </ul>
        )}
      </form>

      {error !== null && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}

      {scenes.state.status === "loading" && <StateView kind="loading" title="Загрузка сцен" />}

      {scenes.state.status === "error" && (
        <StateView
          kind="error"
          title="Не удалось загрузить сцены"
          message={scenes.state.error.message}
          onRetry={scenes.reload}
        />
      )}

      {scenes.state.status === "ready" && scenes.state.data.length === 0 && (
        <StateView
          kind="empty"
          title="Сцен нет"
          message="Создайте первую сцену, затем добавьте в неё шоты."
        />
      )}

      {scenes.state.status === "ready" &&
        scenes.state.data.map((scene) => (
          <section key={scene.id} className="panel storyboard-scene">
            <div className="panel__head">
              <h2>
                Сцена {scene.sequence_no}
                {scene.title !== null && ` · ${scene.title}`}
              </h2>
            </div>
            <div className="form-row">
              <label className="field field--grow">
                <span>Название сцены</span>
                <input
                  value={sceneTitles[scene.id] ?? scene.title ?? ""}
                  maxLength={200}
                  onChange={(event) =>
                    setSceneTitles((current) => ({ ...current, [scene.id]: event.target.value }))
                  }
                />
              </label>
              <button
                type="button"
                className="button button--small"
                disabled={busy}
                onClick={() => renameScene(scene.id, scene.title)}
              >
                Переименовать
              </button>
            </div>
            <div className="form-row">
              <label className="field">
                <span>Кадры</span>
                <input
                  inputMode="numeric"
                  placeholder="напр. 193"
                  value={draftFrames[scene.id] ?? ""}
                  onChange={(event) =>
                    setDraftFrames((current) => ({ ...current, [scene.id]: event.target.value }))
                  }
                />
              </label>
              <label className="field">
                <span>FPS</span>
                <input
                  inputMode="decimal"
                  placeholder="напр. 24"
                  value={draftFps[scene.id] ?? ""}
                  onChange={(event) =>
                    setDraftFps((current) => ({ ...current, [scene.id]: event.target.value }))
                  }
                />
              </label>
              <button
                type="button"
                className="button button--small"
                disabled={busy}
                onClick={() => addShot(scene.id)}
              >
                Добавить шот
              </button>
            </div>

            {scene.shots.length === 0 ? (
              <p className="muted">В сцене пока нет шотов.</p>
            ) : (
              <div className="storyboard-strip">
                {scene.shots.map((shot) => (
                  <a key={shot.id} className="shot-card" href={`#/shots/${shot.id}`}>
                    <span className="shot-card__media">
                      {shot.start_keyframe_content_url !== null ? (
                        <img src={shot.start_keyframe_content_url} alt="" loading="lazy" />
                      ) : (
                        <span className="shot-card__empty">нет кадра</span>
                      )}
                      <span className="shot-card__number">{String(shot.sequence_no).padStart(2, "0")}</span>
                      {shot.approved_attempt_id !== null && <span className="shot-card__star" title="Утверждённый дубль">★</span>}
                    </span>
                    <span className="shot-card__body">
                      <strong>Шот {shot.sequence_no}</strong>
                      <span>{shot.target_duration_frames === null ? "—" : `${shot.target_duration_frames} кадров`}</span>
                      <StatusBadge status={shot.status} />
                    </span>
                  </a>
                ))}
              </div>
            )}
          </section>
        ))}
    </section>
  );
}
