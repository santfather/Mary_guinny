import { useEffect, useMemo, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";

import { api } from "../api/client";
import type {
  PresetInfo,
  QuickGeneration,
  QuickInput,
  ReferenceAsset,
  RenderAgentStatus,
} from "../api/types";
import { JobProgress } from "../components/JobProgress";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../errorMessage";

type SeedMode = "random" | "fixed";

export function QuickGeneratePage({ projectId }: { projectId: string | null }) {
  const presets = useAsync(() => api.presets(), []);
  const history = useAsync(() => api.quickGenerations(30), []);
  const agent = useAsync(() => api.renderAgentStatus(), []);

  const [prompt, setPrompt] = useState("");
  const [preset, setPreset] = useState<"safe" | "wide" | "legacy_512">("safe");
  const [width, setWidth] = useState(576);
  const [height, setHeight] = useState(1024);
  const [frames, setFrames] = useState(73);
  const [fps, setFps] = useState(24);
  const [seedMode, setSeedMode] = useState<SeedMode>("random");
  const [seed, setSeed] = useState("");
  const [inputArtifact, setInputArtifact] = useState<QuickInput | null>(null);
  const [inputReference, setInputReference] = useState<ReferenceAsset | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [repeatSource, setRepeatSource] = useState<QuickGeneration | null>(null);

  const library = useAsync(
    () => (projectId === null ? Promise.resolve([] as ReferenceAsset[]) : api.projectReferences(projectId)),
    [projectId],
  );

  const presetOptions = presets.state.status === "ready" ? presets.state.data.presets : [];
  const libraryImages =
    library.state.status === "ready"
      ? library.state.data.filter(
          (asset) =>
            (asset.mime_type === null || asset.mime_type.startsWith("image/")) &&
            asset.status !== "rejected" &&
            asset.status !== "superseded",
        )
      : [];

  useEffect(() => {
    if (presets.state.status !== "ready") return;
    const selected = presets.state.data.presets.find((item) => item.name === preset);
    if (selected !== undefined) {
      setWidth(selected.width);
      setHeight(selected.height);
    }
  }, [presets.state, preset]);

  const selectedPreset = useMemo(
    () => presetOptions.find((item) => item.name === preset) ?? null,
    [presetOptions, preset],
  );

  const warning =
    agent.state.status === "ready" && agent.state.data.worker_online
      ? admissionWarning(agent.state.data)
      : agent.state.status === "ready"
        ? "Worker не в сети: job останется в очереди до запуска воркера."
        : null;

  async function uploadImage(event: ChangeEvent<HTMLInputElement>): Promise<void> {
    const file = event.target.files?.[0];
    if (file === undefined) return;
    setBusy(true);
    setError(null);
    try {
      const uploaded = await api.uploadQuickInput(file);
      setInputArtifact(uploaded);
      setInputReference(null);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
      event.target.value = "";
    }
  }

  function chooseReference(referenceId: string): void {
    const reference = libraryImages.find((asset) => asset.id === referenceId) ?? null;
    setInputReference(reference);
    setInputArtifact(null);
  }

  function applyPreset(name: "safe" | "wide" | "legacy_512"): void {
    setPreset(name);
    const selected = presetOptions.find((item) => item.name === name);
    if (selected !== undefined) {
      setWidth(selected.width);
      setHeight(selected.height);
      setFps(24);
    }
  }

  function repeat(item: QuickGeneration): void {
    setPrompt(item.prompt);
    setPreset((item.preset as "safe" | "wide" | "legacy_512" | null) ?? "safe");
    setWidth(item.width);
    setHeight(item.height);
    setFrames(item.frames);
    setFps(item.fps);
    setSeedMode("fixed");
    setSeed(String(item.seed));
    setInputArtifact(
      item.input_artifact_id !== null && item.input_content_url !== null
        ? {
            id: item.input_artifact_id,
            content_url: item.input_content_url,
            sha256: "",
            bytes: 0,
            mime_type: "image/*",
            width: item.width,
            height: item.height,
          }
        : null,
    );
    setInputReference(null);
    setRepeatSource(item);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (prompt.trim() === "") {
      setError("Введите prompt");
      return;
    }
    if (inputArtifact === null && inputReference === null) {
      setError("Загрузите изображение или выберите изображение из библиотеки");
      return;
    }
    if (width % 8 !== 0 || height % 8 !== 0) {
      setError("Ширина и высота должны быть кратны 8");
      return;
    }
    if (frames < 9 || frames > 257 || frames % 8 !== 1) {
      setError("Кадры должны быть 8k+1 в диапазоне 9…257");
      return;
    }
    if (fps < 1 || fps > 60) {
      setError("FPS должен быть в диапазоне 1…60");
      return;
    }
    let parsedSeed: number | undefined;
    if (seedMode === "fixed") {
      if (!/^\d+$/.test(seed.trim())) {
        setError("Seed должен быть неотрицательным целым числом");
        return;
      }
      parsedSeed = Number(seed);
      if (parsedSeed > 2**31 - 1) {
        setError("Seed должен быть не больше 2147483647");
        return;
      }
    }
    setBusy(true);
    try {
      const created = await api.createQuickGeneration({
        prompt: prompt.trim(),
        input_artifact_id: inputArtifact?.id,
        input_reference_id: inputReference?.id,
        input_project_id:
          inputReference !== null && projectId !== null ? projectId : undefined,
        workflow: "ltx23_mlx_q4_i2v",
        preset,
        seed: parsedSeed,
        width,
        height,
        frames,
        fps,
      });
      setJobId(created.job_id);
      setNotice(`Quick Generate поставлен в очередь: job ${created.job_id.slice(0, 8)}`);
      setRepeatSource(null);
      history.reload();
      agent.reload();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  const historyItems = history.state.status === "ready" ? history.state.data : [];
  const current = jobId === null ? null : historyItems.find((item) => item.job_id === jobId) ?? null;

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Быстрая генерация</h1>
          <p className="muted">
            Разовый image-to-video без проекта, сцены или шота. Используется тот же
            worker, singleton и memory guards, что и обычные рендеры.
          </p>
        </div>
      </header>

      {warning !== null && <p className="warn" role="status">{warning}</p>}

      <form className="panel" onSubmit={submit}>
        <h2>Параметры</h2>
        <p className="muted">
          Установленный workflow поддерживает только image-to-video с одним входным
          изображением. Negative prompt, steps и text-to-video в нём недоступны.
        </p>
        <div className="form-row">
          <label className="field field--grow">
            <span>Prompt</span>
            <textarea
              rows={3}
              value={prompt}
              maxLength={20000}
              onChange={(event) => setPrompt(event.target.value)}
            />
          </label>
        </div>

        <div className="form-row">
          <label className="field field--grow">
            <span>Входное изображение</span>
            <input type="file" accept="image/png,image/jpeg" onChange={(event) => void uploadImage(event)} />
          </label>
          {projectId !== null && libraryImages.length > 0 && (
            <label className="field field--grow">
              <span>Или из библиотеки проекта</span>
              <select
                value={inputReference?.id ?? ""}
                onChange={(event) => chooseReference(event.target.value)}
              >
                <option value="">— не выбрано —</option>
                {libraryImages.map((asset) => (
                  <option key={asset.id} value={asset.id}>
                    {asset.role ?? asset.kind} · {asset.sha256.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {(inputArtifact !== null || inputReference !== null) && (
          <div className="form-row">
            <img
              className="thumb"
              src={inputArtifact?.content_url ?? inputReference?.content_url}
              alt="Входное изображение Quick Generate"
            />
            <button
              type="button"
              className="button button--ghost"
              onClick={() => {
                setInputArtifact(null);
                setInputReference(null);
              }}
            >
              Убрать изображение
            </button>
          </div>
        )}

        <div className="form-row">
          <label className="field field--grow">
            <span>Workflow</span>
            <select value="ltx23_mlx_q4_i2v" disabled>
              <option value="ltx23_mlx_q4_i2v">LTX-2.3 MLX q4 · image-to-video</option>
            </select>
          </label>
          <label className="field">
            <span>Пресет</span>
            <select value={preset} onChange={(event) => applyPreset(event.target.value as "safe" | "wide" | "legacy_512")}>
              {(presetOptions.length > 0 ? presetOptions : []).map((item: PresetInfo) => (
                <option key={item.name} value={item.name}>
                  {item.label} · {item.width}×{item.height}
                </option>
              ))}
              {presetOptions.length === 0 && <option value={preset}>safe</option>}
            </select>
          </label>
        </div>
        {selectedPreset !== null && (
          <p className="muted">{selectedPreset.note}</p>
        )}

        <div className="form-row">
          <label className="field">
            <span>Ширина</span>
            <input
              type="number"
              min={64}
              max={3840}
              step={8}
              value={width}
              onChange={(event) => setWidth(Number(event.target.value))}
            />
          </label>
          <label className="field">
            <span>Высота</span>
            <input
              type="number"
              min={64}
              max={2160}
              step={8}
              value={height}
              onChange={(event) => setHeight(Number(event.target.value))}
            />
          </label>
          <label className="field">
            <span>Кадры (8k+1)</span>
            <input
              type="number"
              min={9}
              max={257}
              step={8}
              value={frames}
              onChange={(event) => setFrames(Number(event.target.value))}
            />
          </label>
          <label className="field">
            <span>FPS</span>
            <input
              type="number"
              min={1}
              max={60}
              value={fps}
              onChange={(event) => setFps(Number(event.target.value))}
            />
          </label>
        </div>

        <div className="form-row">
          <label className="field">
            <span>Seed</span>
            <select value={seedMode} onChange={(event) => setSeedMode(event.target.value as SeedMode)}>
              <option value="random">random</option>
              <option value="fixed">fixed</option>
            </select>
          </label>
          {seedMode === "fixed" && (
            <label className="field">
              <span>Значение seed</span>
              <input
                inputMode="numeric"
                value={seed}
                onChange={(event) => setSeed(event.target.value)}
              />
            </label>
          )}
        </div>

        {error !== null && <p className="alert" role="alert">{error}</p>}
        {notice !== null && <p className="notice">{notice}</p>}
        <div className="actions">
          <button className="button button--ok" type="submit" disabled={busy}>
            {busy ? "…" : "Поставить в очередь"}
          </button>
          {repeatSource !== null && <span className="muted">Повтор параметров: {repeatSource.id.slice(0, 8)}</span>}
        </div>
      </form>

      {jobId !== null && (
        <JobProgress
          jobId={jobId}
          onSettled={() => {
            history.reload();
            agent.reload();
          }}
        />
      )}

      {current?.output_content_url !== null && current?.output_content_url !== undefined && (
        <section className="panel">
          <h2>Результат</h2>
          <video className="attempt-video" controls preload="metadata" src={current.output_content_url} />
          <p className="muted">
            {current.width}×{current.height} · {current.frames} кадров · {current.fps} fps · seed {current.seed}
          </p>
          <a className="button button--small" href={current.output_content_url} download>
            Скачать MP4
          </a>
        </section>
      )}

      <section className="panel">
        <div className="panel__head">
          <h2>История Quick Generate</h2>
          <button
            className="button button--small"
            type="button"
            onClick={() => {
              history.reload();
              agent.reload();
            }}
          >
            Обновить
          </button>
        </div>
        {history.state.status === "loading" && <StateView kind="loading" title="Загрузка истории" />}
        {history.state.status === "error" && (
          <StateView
            kind="error"
            title="Не удалось загрузить историю"
            message={history.state.error.message}
            onRetry={history.reload}
          />
        )}
        {history.state.status === "ready" && historyItems.length === 0 && (
          <StateView kind="empty" title="Истории нет" message="Первая быстрая генерация появится здесь." />
        )}
        {historyItems.length > 0 && (
          <ul className="list">
            {historyItems.map((item) => (
              <li key={item.id} className="list__item list__item--attempt">
                {item.output_content_url !== null && (
                  <video className="attempt-video" controls preload="metadata" src={item.output_content_url} />
                )}
                <div className="list__main">
                  <div className="list__meta">
                    <StatusBadge status={item.status} />
                    {item.error_code !== null && <span className="muted">{item.error_code}</span>}
                    <span className="muted">
                      {item.width}×{item.height} · {item.frames} кадров · {item.fps} fps · seed {item.seed}
                    </span>
                  </div>
                  <span className="muted">{item.prompt}</span>
                  <span className="muted mono">
                    job {item.job_id.slice(0, 8)} · {new Date(item.created_at).toLocaleString("ru-RU")}
                  </span>
                </div>
                <div className="list__actions">
                  {item.output_content_url !== null && (
                    <a className="button button--small" href={item.output_content_url} download>
                      Скачать
                    </a>
                  )}
                  <button className="button button--small" type="button" onClick={() => repeat(item)}>
                    Повторить
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}

function admissionWarning(status: RenderAgentStatus): string | null {
  if (!status.worker_online) return null;
  if (status.memory.level !== null && status.memory.level >= 2) {
    return `Память: ${status.memory.reason ?? "high"}. Новые GPU-задания могут быть заблокированы admission.`;
  }
  if (status.admission.allowed === false) {
    return `Admission сейчас заблокирован: ${status.admission.reason ?? "unknown"}.`;
  }
  return null;
}
