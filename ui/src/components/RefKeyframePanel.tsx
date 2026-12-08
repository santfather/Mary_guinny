import { useState } from "react";

import { api } from "../api/client";
import type { ReferenceAsset, ShotDetail } from "../api/types";
import { errorMessage } from "../errorMessage";
import {
  MAX_REF_KEYFRAME_REFERENCES,
  toggleSelection,
  usableForRefKeyframe,
} from "../refKeyframe";
import { JobProgress } from "./JobProgress";
import { Button } from "../ui/Button";

/**
 * DECISIONS §4.35: стартовый кадр по 1–5 референсам (FLUX.2 klein).
 *
 * Референсы подаются в порядке выбора: в описании это «image 1», «image 2», …
 * Результат — keyframe-попытка в списке «Попытки»; стартовым её делает
 * человек кнопкой «Сделать стартовым», дальше — обычный рендер видео.
 */

const SIZES: { label: string; width: number; height: number }[] = [
  { label: "Горизонтальное 640×384", width: 640, height: 384 },
  { label: "Вертикальное 384×640", width: 384, height: 640 },
  { label: "Вертикальное 576×1024 (макс. качество, как пресет)", width: 576, height: 1024 },
  { label: "Квадрат 512×512", width: 512, height: 512 },
];

export function RefKeyframePanel({
  shot,
  assets,
  onChanged,
}: {
  shot: ShotDetail;
  assets: ReferenceAsset[];
  onChanged: () => void;
}) {
  const linked = new Set(shot.references.map((link) => link.reference.id));
  const candidates = assets
    .filter(usableForRefKeyframe)
    .sort((a, b) => Number(linked.has(b.id)) - Number(linked.has(a.id)));
  const [selected, setSelected] = useState<string[]>([]);
  const [prompt, setPrompt] = useState("");
  const [sizeIndex, setSizeIndex] = useState(0);
  const [seedText, setSeedText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);

  async function submit(): Promise<void> {
    const seedValue = seedText.trim();
    const seed = seedValue === "" ? null : Number(seedValue);
    if (seed !== null && (!Number.isInteger(seed) || seed < 0)) {
      setError("Seed должен быть целым числом ≥ 0");
      return;
    }
    const size = SIZES[sizeIndex];
    setBusy(true);
    setError(null);
    try {
      const queued = await api.refKeyframe(shot.id, {
        reference_asset_ids: selected,
        prompt: prompt.trim(),
        video_width: size.width,
        video_height: size.height,
        seed,
      });
      setJobId(queued.job_id);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Кадр по референсам</h2>
        <span className="muted">
          {selected.length}/{MAX_REF_KEYFRAME_REFERENCES}
        </span>
      </div>
      <p className="muted">
        Выберите до {MAX_REF_KEYFRAME_REFERENCES} референсов (персонажи, локация, предметы) и
        опишите сцену. В описании ссылайтесь на них по порядку выбора: «the cat from image 1»,
        «image 2»… FLUX.2 klein соберёт стартовый кадр (около минуты); затем нажмите «Сделать
        стартовым» в списке попыток и запустите рендер видео.
      </p>

      {candidates.length === 0 ? (
        <p className="muted">В проекте нет изображений-референсов: загрузите их ниже.</p>
      ) : (
        <div className="grid">
          {candidates.map((asset) => {
            const order = selected.indexOf(asset.id);
            return (
              <label key={asset.id} className="reference">
                <span className="reference__image">
                  <img src={asset.content_url} alt="Референс" />
                </span>
                <span className="reference__meta">
                  <input
                    type="checkbox"
                    checked={order >= 0}
                    disabled={
                      order < 0 && selected.length >= MAX_REF_KEYFRAME_REFERENCES
                    }
                    onChange={() => setSelected((current) => toggleSelection(current, asset.id))}
                  />
                  {order >= 0 && <span className="badge badge--ok">image {order + 1}</span>}
                  {linked.has(asset.id) && <span className="badge">в шоте</span>}
                  <span className="muted">{asset.role ?? asset.kind}</span>
                </span>
              </label>
            );
          })}
        </div>
      )}

      <label className="field">
        <span>Описание кадра</span>
        <textarea
          rows={4}
          value={prompt}
          placeholder="Wide shot of a rock stage. On the left, the cat from image 1 sings into a microphone; on the right, the cat from image 2 plays a red guitar…"
          onChange={(event) => setPrompt(event.target.value)}
        />
      </label>
      <div className="reference__actions">
        <label className="field field--inline">
          <span>Размер видео</span>
          <select
            value={sizeIndex}
            onChange={(event) => setSizeIndex(Number(event.target.value))}
          >
            {SIZES.map((size, index) => (
              <option key={size.label} value={index}>
                {size.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field field--inline">
          <span>Seed</span>
          <input
            type="text"
            inputMode="numeric"
            placeholder="авто"
            value={seedText}
            onChange={(event) => setSeedText(event.target.value)}
          />
        </label>
        <Button
          type="button"
          variant="approve" size="sm"
          disabled={busy || selected.length === 0 || prompt.trim() === ""}
          onClick={() => void submit()}
        >
          {busy ? "…" : "Собрать кадр"}
        </Button>
      </div>
      {error !== null && <p className="error">{error}</p>}
      {jobId !== null && (
        <JobProgress jobId={jobId} projectId={shot.project_id} onSettled={onChanged} />
      )}
    </section>
  );
}
