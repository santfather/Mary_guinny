import { useState } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { useToast } from "../ui/Toast";
import { Icon } from "../ui/icons";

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
  const [createOpen, setCreateOpen] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [addingSceneId, setAddingSceneId] = useState<string | null>(null);
  const [selectionMode, setSelectionMode] = useState(false);
  const toast = useToast();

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
      setCreateOpen(false);
      toast.push({ tone: "ok", title: "Сцена создана" });
    });
  }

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
      await api.createShot(sceneId, { target_duration_frames: frames, timeline_fps: fps });
      setDraftFrames((current) => ({ ...current, [sceneId]: "" }));
      setDraftFps((current) => ({ ...current, [sceneId]: "" }));
      setAddingSceneId(null);
      toast.push({ tone: "ok", title: "Шот добавлен" });
    });
  }

  function renameScene(sceneId: string, fallback: string | null): void {
    const next = (sceneTitles[sceneId] ?? fallback ?? "").trim();
    void run(async () => {
      await api.updateScene(sceneId, { title: next === "" ? null : next });
      setRenamingId(null);
      toast.push({ tone: "ok", title: "Сцена переименована" });
    });
  }

  function toggleShot(shotId: string): void {
    setSelectedShotIds((current) => current.includes(shotId) ? current.filter((id) => id !== shotId) : [...current, shotId]);
  }

  function addRun(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void run(async () => {
      const created = await api.createSeriesRun(projectId, {
        title: runTitle.trim() === "" ? undefined : runTitle.trim(),
        shot_ids: selectedShotIds.length === 0 ? undefined : selectedShotIds,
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
        <Button variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>Сцена</Button>
      </header>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Новая сцена"
        footer={(
          <>
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>Отмена</Button>
            <Button variant="primary" type="submit" form="create-scene" loading={busy}>Создать сцену</Button>
          </>
        )}
      >
        <form id="create-scene" onSubmit={addScene}>
          <label className="field field--grow">
            <span>Название</span>
            <input autoFocus type="text" value={title} placeholder="Сцена без названия" onChange={(event) => setTitle(event.target.value)} />
          </label>
        </form>
      </Modal>

      <form className="panel storyboard-run" id="run-form" onSubmit={addRun}>
        <div className="panel__head"><h2>Прогон серии</h2><span className="muted">одна тяжёлая job за раз</span></div>
        <p className="muted">Неготовые шоты попадают в прогон как пропущенные.</p>
        <div className="form-row">
          <label className="field field--grow">
            <span>Название прогона</span>
            <input type="text" value={runTitle} placeholder="NLB-single" onChange={(event) => setRunTitle(event.target.value)} />
          </label>
          <Button variant={selectionMode ? "secondary" : "ghost"} type="button" onClick={() => setSelectionMode((value) => !value)}>
            {selectionMode ? "Готово" : "Выбрать для прогона"}
          </Button>
          <label className="field field--inline">
            <input type="checkbox" checked={stopOnError} onChange={(event) => setStopOnError(event.target.checked)} />
            <span>Пауза при ошибке</span>
          </label>
          <Button variant="secondary" type="submit" disabled={busy}>Запустить прогон</Button>
        </div>
        <p className="muted">Выбрано: {selectedShotIds.length === 0 ? "все шоты" : `${selectedShotIds.length} шотов`}</p>

        {runs.state.status === "ready" && runs.state.data.length > 0 && (
          <ul className="list">
            {runs.state.data.map((item) => (
              <li key={item.run_id}>
                <a className="list__item" href={`#/series/${item.run_id}`}>
                  <div className="list__main">
                    <strong>{item.title ?? "Прогон"}</strong>
                    <span className="muted">{item.total_items} шотов · {new Date(item.created_at).toLocaleString("ru-RU")}</span>
                  </div>
                  <StatusBadge status={item.status} />
                </a>
              </li>
            ))}
          </ul>
        )}
      </form>

      {error !== null && <p className="alert" role="alert">{error}</p>}
      {scenes.state.status === "loading" && <StateView kind="loading" title="Загрузка сцен" />}
      {scenes.state.status === "error" && (
        <StateView kind="error" title="Не удалось загрузить сцены" message={scenes.state.error.message} onRetry={scenes.reload} />
      )}
      {scenes.state.status === "ready" && scenes.state.data.length === 0 && (
        <StateView kind="empty" title="Сцен нет" message="Создайте первую сцену, затем добавьте в неё шоты." />
      )}

      {scenes.state.status === "ready" && scenes.state.data.map((scene) => (
        <section key={scene.id} className="panel storyboard-scene">
          <div className="panel__head">
            <h2>Сцена {scene.sequence_no}{scene.title !== null && ` · ${scene.title}`}</h2>
            {renamingId !== scene.id && (
              <Button variant="ghost" size="sm" icon="settings" aria-label={`Переименовать сцену ${scene.sequence_no}`} onClick={() => setRenamingId(scene.id)}>Переименовать</Button>
            )}
          </div>

          {renamingId === scene.id && (
            <div className="form-row">
              <label className="field field--grow">
                <span>Название сцены</span>
                <input autoFocus value={sceneTitles[scene.id] ?? scene.title ?? ""} maxLength={200} onChange={(event) => setSceneTitles((current) => ({ ...current, [scene.id]: event.target.value }))} />
              </label>
              <Button variant="secondary" size="sm" type="button" disabled={busy} onClick={() => renameScene(scene.id, scene.title)}>Переименовать</Button>
              <Button variant="ghost" size="sm" type="button" onClick={() => setRenamingId(null)}>Отмена</Button>
            </div>
          )}

          {addingSceneId === scene.id && (
            <div className="add-shot-popover">
              <div className="form-row">
                <label className="field">
                  <span>Кадры</span>
                  <input autoFocus inputMode="numeric" placeholder="напр. 193" value={draftFrames[scene.id] ?? ""} onChange={(event) => setDraftFrames((current) => ({ ...current, [scene.id]: event.target.value }))} />
                </label>
                <label className="field">
                  <span>FPS</span>
                  <input inputMode="decimal" placeholder="напр. 24" value={draftFps[scene.id] ?? ""} onChange={(event) => setDraftFps((current) => ({ ...current, [scene.id]: event.target.value }))} />
                </label>
                <Button variant="secondary" size="sm" type="button" disabled={busy} onClick={() => addShot(scene.id)}>Добавить шот</Button>
                <Button variant="ghost" size="sm" type="button" onClick={() => setAddingSceneId(null)}>Отмена</Button>
              </div>
            </div>
          )}

          <div className="storyboard-strip">
            {scene.shots.map((shot) => (
              <div className={`shot-card-wrap ${selectedShotIds.includes(shot.id) ? "is-selected" : ""}`} key={shot.id}>
                <a className="shot-card" href={`#/shots/${shot.id}`}>
                  <span className="shot-card__media">
                    {shot.start_keyframe_content_url !== null ? <img src={shot.start_keyframe_content_url} alt="" loading="lazy" /> : <span className="shot-card__empty">нет кадра</span>}
                    <span className="shot-card__number">{String(shot.sequence_no).padStart(2, "0")}</span>
                    {shot.approved_attempt_id !== null && <span className="shot-card__star" title="Утверждённый дубль">★</span>}
                  </span>
                  <span className="shot-card__body">
                    <strong>Шот {shot.sequence_no}</strong>
                    <span>{shot.target_duration_frames === null ? "—" : `${shot.target_duration_frames} кадров`}</span>
                    <StatusBadge status={shot.status} />
                  </span>
                </a>
                {selectionMode && (
                  <label className="shot-card__select">
                    <input type="checkbox" checked={selectedShotIds.includes(shot.id)} onChange={() => toggleShot(shot.id)} />
                    <span>В прогон</span>
                  </label>
                )}
              </div>
            ))}
            {scene.shots.length === 0 && <p className="muted">В сцене пока нет шотов.</p>}
            <button type="button" className="add-shot-card" onClick={() => setAddingSceneId(scene.id)}>
              <Icon name="plus" size={22} />
              <span>Шот</span>
            </button>
          </div>
        </section>
      ))}

      {selectionMode && (
        <div className="series-selection-bar">
          <span>Выбрано: {selectedShotIds.length === 0 ? "все шоты" : selectedShotIds.length}</span>
          <Button variant="ghost" size="sm" type="button" onClick={() => { setSelectionMode(false); setSelectedShotIds([]); }}>Сбросить</Button>
          <Button variant="primary" type="submit" form="run-form">Запустить прогон</Button>
        </div>
      )}
    </section>
  );
}
