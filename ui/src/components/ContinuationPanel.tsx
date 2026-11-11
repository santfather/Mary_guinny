import { useEffect, useState } from "react";

import { api, ApiError } from "../api/client";
import type {
  ContinuationFrame,
  Continuity,
  FramePosition,
  ShotDetail,
} from "../api/types";
import { useAsync } from "../hooks/useAsync";
import { canApproveReference, canRejectReference } from "../labels";
import { StatusBadge } from "./StatusBadge";
import { errorMessage } from "../errorMessage";

const POSITIONS: FramePosition[] = ["last", "first", "time_s"];

const POSITION_LABELS: Record<FramePosition, string> = {
  last: "последний декодируемый кадр",
  first: "первый кадр",
  time_s: "кадр по времени",
};

const WARNING_LABELS: Record<string, string> = {
  extend_not_supported:
    "Стороны ролика не кратны 64 px или кадров меньше 25 — модель обрежет кадр.",
  fps_unknown: "FPS не определён: проверьте длительность и кадры вручную.",
};

function frameLabel(frame: ContinuationFrame): string {
  if (frame.position === "time_s" && frame.time_s !== null) {
    return `${frame.time_s.toFixed(2)} с`;
  }
  return frame.position === "first"
    ? "первый кадр"
    : frame.position === "last"
      ? "последний кадр"
      : "кадр";
}

function percent(value: number): string {
  return `${(value * 100).toFixed(1)} %`;
}

function Metrics({ continuity }: { continuity: Continuity | null }) {
  if (continuity === null) {
    return <p className="muted">Диагностика недоступна: обновите панель.</p>;
  }
  if (continuity.status !== "ok" || continuity.seam === null) {
    return (
      <>
        <p className="muted">
          <span className="badge badge--warn">ожидает рендера</span> Готового видео
          продолжения нет: метрики появятся после рендера, выдуманных чисел нет.
        </p>
        <ul className="required__list">
          {continuity.notes.map((note) => (
            <li key={note}>
              <span className="muted">{note}</span>
            </li>
          ))}
        </ul>
      </>
    );
  }
  const { seam, baseline, jump_ratio: jumpRatio } = continuity;
  return (
    <>
      <p className="muted mono">
        SSIM {seam.ssim.toFixed(3)} · разница {seam.mean_abs_diff.toFixed(2)} · яркость{" "}
        {percent(seam.luma_delta_ratio)} · резко изменено{" "}
        {percent(seam.changed_ratio)}
        {jumpRatio !== null && ` · скачок ${jumpRatio.toFixed(2)}×`}
      </p>
      {baseline !== null && (
        <p className="muted mono">
          внутриклиповый фон: SSIM {baseline.ssim_mean.toFixed(3)} (min{" "}
          {baseline.ssim_min.toFixed(3)}) · разница{" "}
          {baseline.mean_abs_diff_mean.toFixed(2)} · выборка {baseline.samples} кадров
        </p>
      )}
      <ul className="required__list">
        {continuity.notes.map((note) => (
          <li key={note}>
            <span className="muted">{note}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

interface ContinuationPanelProps {
  shot: ShotDetail;
  onChanged: () => void;
}

/**
 * WP-VIDEO-CONTINUATION-02: «Продолжить из видео».
 *
 * Исходный MP4 сохраняется без изменений, кадр извлекается на сервере
 * (последний / первый / по времени) и становится обычным референсом шота.
 * Дальше — штатный путь: утверждение кадра → `keyframe` → `promote-keyframe` →
 * рендер. Approved-записи и стартовые кадры не перезаписываются.
 */
export function ContinuationPanel({ shot, onChanged }: ContinuationPanelProps) {
  const inventory = useAsync(() => api.continuation(shot.id), [shot.id]);

  const [sourceId, setSourceId] = useState("");
  const [position, setPosition] = useState<FramePosition>("last");
  const [timeText, setTimeText] = useState("0");
  const [pendingKeyframe, setPendingKeyframe] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const data = inventory.state.status === "ready" ? inventory.state.data : null;
  const sources = data?.sources ?? [];
  const frames = data?.frames ?? [];
  const source =
    sources.find((item) => item.artifact_id === sourceId) ?? sources[0] ?? null;

  const sourceKeys = sources.map((item) => item.artifact_id).join("|");
  useEffect(() => {
    if (sources.length > 0 && !sources.some((item) => item.artifact_id === sourceId)) {
      setSourceId(sources[0].artifact_id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceKeys, sourceId]);

  // Диагностика стыка: 409/422 — нет исходника или кадров, это не ошибка панели.
  const continuity = useAsync<Continuity | null>(
    () => {
      if (sources.length === 0) return Promise.resolve(null);
      return api.continuity(shot.id).catch((failure: unknown) => {
        if (failure instanceof ApiError && (failure.status === 409 || failure.status === 422)) {
          return null;
        }
        throw failure;
      });
    },
    [shot.id, sourceKeys, shot.approved_attempt_id, shot.start_keyframe_artifact_id],
  );

  // Ключевой кадр, созданный из видео-кадра, уже выбран стартовым?
  const promotedFromVideo =
    shot.start_keyframe_attempt_id !== null &&
    shot.attempts.some(
      (attempt) =>
        attempt.id === shot.start_keyframe_attempt_id &&
        attempt.kind === "keyframe" &&
        attempt.render_parameters?.source === "continuation_frame",
    );

  async function run(key: string, action: () => Promise<void>): Promise<void> {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  function upload(file: File | null): void {
    if (file === null) return;
    void run("upload", async () => {
      const item = await api.uploadContinuationSource(shot.id, file);
      setSourceId(item.artifact_id);
      inventory.reload();
      onChanged();
      setNotice(
        `Видео сохранено без изменений: ${item.width}×${item.height}, ` +
          `${item.duration_s.toFixed(2)} с, sha256 ${item.sha256.slice(0, 12)}.`,
      );
    });
  }

  function extract(): void {
    if (source === null) return;
    const time = Number(timeText.replace(",", "."));
    if (
      position === "time_s" &&
      (!Number.isFinite(time) || time < 0 || time >= source.duration_s)
    ) {
      setError(
        `Время кадра должно быть в диапазоне 0…${source.duration_s.toFixed(2)} с`,
      );
      return;
    }
    void run("extract", async () => {
      const frame = await api.extractFrame(
        source.artifact_id,
        position,
        position === "time_s" ? time : undefined,
      );
      inventory.reload();
      onChanged();
      setNotice(
        frame.status === "approved"
          ? "Такой кадр уже извлечён и утверждён — он в списке ниже."
          : `Кадр извлечён (${POSITION_LABELS[position]}). Утвердите его, чтобы сделать стартовым.`,
      );
    });
  }

  function review(frame: ContinuationFrame, decision: "approve" | "reject"): void {
    void run(`${decision}-${frame.reference_asset_id}`, async () => {
      if (decision === "approve") await api.approve(frame.reference_asset_id, shot.project_id);
      else await api.reject(frame.reference_asset_id, shot.project_id);
      inventory.reload();
      onChanged();
      setNotice(
        decision === "approve"
          ? "Кадр утверждён человеком. Оригинальный ролик не изменялся."
          : "Кадр отклонён. Approved-кадры и стартовый кадр не изменялись.",
      );
    });
  }

  function createKeyframe(frame: ContinuationFrame): void {
    void run(`keyframe-${frame.reference_asset_id}`, async () => {
      const keyframe = await api.keyframe(shot.id, null, frame.reference_asset_id);
      setPendingKeyframe(keyframe.attempt_id);
      onChanged();
      setNotice(
        `Стартовый кадр создан из видео-кадра (attempt ${keyframe.attempt_id.slice(0, 8)}). ` +
          "Осталось сделать его стартовым.",
      );
    });
  }

  function promote(): void {
    if (pendingKeyframe === null) return;
    void run("promote", async () => {
      await api.promoteKeyframe(shot.id, pendingKeyframe);
      setPendingKeyframe(null);
      onChanged();
      setNotice("Стартовый кадр назначен. Можно готовить рендер продолжения.");
    });
  }

  function prepare(): void {
    void run("queue", async () => {
      const queued = await api.renderShot(shot.id);
      onChanged();
      setNotice(`Рендер продолжения поставлен в очередь: job ${queued.job_id}`);
    });
  }

  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Продолжить из видео</h2>
        <span className="badge">Video Continuation MVP</span>
        {promotedFromVideo && (
          <span className="badge badge--ok">стартовый кадр из видео</span>
        )}
      </div>
      <p className="muted">
        Загрузите MP4 предыдущего дубля, извлеките кадр и проведите его штатным путём:
        утверждение → keyframe → стартовый кадр → рендер. Исходный ролик сохраняется
        байт-в-байт и не изменяется.
      </p>

      {inventory.state.status === "error" && (
        <p className="alert" role="alert">
          {inventory.state.error.message}
        </p>
      )}

      <div className="continuation-block">
        <h3>1. Исходное видео</h3>
        <div className="form-row">
          <label className="field field--grow">
            <span>Загрузить MP4 (до 256 МиБ, до 10 минут)</span>
            <input
              type="file"
              accept=".mp4,video/mp4"
              disabled={busy !== null}
              onChange={(event) => {
                upload(event.target.files?.[0] ?? null);
                event.target.value = "";
              }}
            />
          </label>
        </div>

        {sources.length === 0 ? (
          <p className="muted">
            Исходников нет. Загрузите готовый ролик этого шота: файл будет проверен
            ffprobe и сохранён как immutable-артефакт.
          </p>
        ) : (
          <div className="form-row">
            <label className="field field--grow">
              <span>Исходник шота</span>
              <select
                value={source?.artifact_id ?? ""}
                onChange={(event) => setSourceId(event.target.value)}
              >
                {sources.map((item) => (
                  <option key={item.artifact_id} value={item.artifact_id}>
                    {item.original_name ?? item.sha256.slice(0, 8)} ·{" "}
                    {item.width}×{item.height} · {item.duration_s.toFixed(2)} с
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}

        {source !== null && (
          <>
            <video
              className="attempt-video"
              controls
              preload="metadata"
              src={source.content_url}
            />
            <span className="muted">
              {source.width}×{source.height} · {source.duration_s.toFixed(2)} с ·{" "}
              {source.fps === null ? "fps неизвестен" : `${source.fps.toFixed(2)} fps`} ·{" "}
              {source.codec ?? "кодек неизвестен"} ·{" "}
              {source.frame_count === null
                ? "кадры неизвестны"
                : `${source.frame_count} кадров`}{" "}
              · {source.has_audio ? "есть аудио" : "без аудио"} ·{" "}
              {(source.bytes / (1024 * 1024)).toFixed(1)} МиБ
            </span>
            <span className="muted mono">sha256 {source.sha256.slice(0, 16)}</span>
            {typeof source.origin_shot_id === "string" && source.origin_shot_id !== "" && (
              <a href={`#/shots/${source.origin_shot_id}`} className="muted mono">
                origin shot {source.origin_shot_id.slice(0, 8)}
              </a>
            )}
            <a href={source.content_url} target="_blank" rel="noreferrer">
              Открыть исходное видео в новой вкладке
            </a>
            {source.warnings.length > 0 && (
              <ul className="required__list">
                {source.warnings.map((warning) => (
                  <li key={warning}>
                    <span className="badge badge--warn">
                      {WARNING_LABELS[warning] ?? warning}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>

      <div className="continuation-block">
        <h3>2. Кадр для продолжения</h3>
        {source === null ? (
          <p className="muted">Сначала загрузите исходное видео.</p>
        ) : (
          <>
            <div className="form-row">
              <label className="field field--grow">
                <span>Позиция кадра</span>
                <select
                  value={position}
                  disabled={busy !== null}
                  onChange={(event) => setPosition(event.target.value as FramePosition)}
                >
                  {POSITIONS.map((value) => (
                    <option key={value} value={value}>
                      {POSITION_LABELS[value]}
                    </option>
                  ))}
                </select>
              </label>
              {position === "time_s" && (
                <label className="field">
                  <span>Время, с</span>
                  <input
                    type="number"
                    min={0}
                    max={source.duration_s}
                    step={0.01}
                    value={timeText}
                    disabled={busy !== null}
                    onChange={(event) => setTimeText(event.target.value)}
                  />
                </label>
              )}
              <button
                type="button"
                className="button"
                disabled={busy !== null}
                onClick={extract}
              >
                {busy === "extract" ? "…" : "Извлечь кадр"}
              </button>
            </div>
            <p className="muted">
              Кадр декодируется на сервере через FFmpeg и сохраняется как PNG-референс
              шота: путь к файлу клиент не передаёт. Для VFR-роликов «последний кадр» —
              последний реально декодируемый.
            </p>
          </>
        )}

        {frames.length === 0 ? (
          <p className="muted">Извлечённых кадров пока нет.</p>
        ) : (
          <ul className="list">
            {frames.map((frame) => (
              <li key={frame.reference_asset_id} className="list__item list__item--attempt">
                <img
                  className="thumb"
                  src={frame.content_url}
                  alt={`Кадр продолжения: ${frameLabel(frame)}`}
                />
                <div className="list__main">
                  <div className="list__meta">
                    <strong>{frameLabel(frame)}</strong>
                    <StatusBadge status={frame.status} />
                    <span className="muted">
                      {frame.width ?? "?"}×{frame.height ?? "?"}
                    </span>
                  </div>
                  <span className="muted mono">{frame.sha256.slice(0, 16)}</span>
                  {frame.source_sha256 !== null && (
                    <span className="muted mono">
                      исходник {frame.source_sha256.slice(0, 12)}
                    </span>
                  )}
                </div>
                <div className="list__actions">
                  <button
                    type="button"
                    className="button button--small button--ok"
                    disabled={busy !== null || !canApproveReference(frame.status)}
                    onClick={() => review(frame, "approve")}
                  >
                    Утвердить кадр
                  </button>
                  <button
                    type="button"
                    className="button button--small button--danger"
                    disabled={busy !== null || !canRejectReference(frame.status)}
                    onClick={() => review(frame, "reject")}
                  >
                    Отклонить
                  </button>
                  <button
                    type="button"
                    className="button button--small"
                    disabled={busy !== null || frame.status !== "approved"}
                    title={
                      frame.status === "approved"
                        ? "Создать keyframe из этого кадра"
                        : "Сначала утвердите кадр"
                    }
                    onClick={() => createKeyframe(frame)}
                  >
                    Создать keyframe
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="continuation-block">
        <h3>3. Стартовый кадр и продолжение</h3>
        <span className="muted">
          {shot.start_keyframe_artifact_id === null
            ? "Стартовый кадр шота не выбран."
            : promotedFromVideo
              ? "Стартовый кадр шота создан из видео-кадра."
              : "Стартовый кадр шота уже выбран (не из видео)."}
        </span>
        <div className="reference__actions">
          <button
            type="button"
            className="button button--small"
            disabled={busy !== null || pendingKeyframe === null}
            onClick={promote}
          >
            {busy === "promote" ? "…" : "Сделать стартовым"}
          </button>
          <button
            type="button"
            className="button button--small button--ok"
            disabled={busy !== null || shot.start_keyframe_artifact_id === null}
            onClick={prepare}
          >
            {busy === "queue" ? "…" : "Подготовить рендер продолжения"}
          </button>
        </div>
        {pendingKeyframe !== null && (
          <p className="muted mono">
            новый keyframe attempt {pendingKeyframe.slice(0, 8)} ждёт назначения
            стартовым
          </p>
        )}
        {shot.start_keyframe_artifact_id === null && (
          <p className="muted">
            Рендер недоступен: сначала утвердите кадр и назначьте стартовый кадр.
          </p>
        )}
      </div>

      <div className="continuation-block">
        <div className="panel__head">
          <h3>4. Непрерывность (диагностика)</h3>
          <span className="badge">не заменяет приёмку</span>
        </div>
        {continuity.state.status === "error" ? (
          <p className="alert" role="alert">
            {continuity.state.error.message}
          </p>
        ) : (
          <Metrics
            continuity={continuity.state.status === "ready" ? continuity.state.data : null}
          />
        )}
      </div>

      {error !== null && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      {notice !== null && <p className="notice">{notice}</p>}
    </section>
  );
}
