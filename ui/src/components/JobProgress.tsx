import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { JobDetail } from "../api/types";
import {
  canCancelJob,
  canRetryJob,
  isActiveJob,
  isRecoveryRequired,
  jobStatusHint,
} from "../jobState";
import { stageLabel, statusLabel } from "../labels";
import { StatusBadge } from "./StatusBadge";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";

const POLL_MS = 3000;

/** Длительность job: для активной — до текущего момента, для завершённой — до `updated_at`. */
function elapsedLabel(start: string, end: string): string {
  const seconds = Math.max(
    0,
    Math.round((new Date(end).getTime() - new Date(start).getTime()) / 1000),
  );
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return minutes > 0 ? `${minutes} мин ${rest} с` : `${rest} с`;
}

/**
 * Прогресс одиночной job: поллинг `GET /api/jobs/{id}`.
 * `progress` — этапная оценка воркера, а не точный процент модели.
 *
 * STAGE 2: `lease_expired` больше не polling-статус; показывается
 * recovery_required + retry. Cancel прерывает polling воркера, но не вызывает
 * глобальный ComfyUI `/interrupt`.
 */
export function JobProgress({
  jobId,
  projectId,
  onSettled,
}: {
  jobId: string;
  projectId?: string;
  onSettled: () => void;
}) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const wasActive = useRef(false);
  const requestId = useRef(0);

  const load = useCallback(() => {
    const current = ++requestId.current;
    api.job(jobId).then(
      (data) => {
        if (current !== requestId.current) return;
        setJob(data);
        setError(null);
      },
      (failure: unknown) => {
        if (current === requestId.current) setError(errorMessage(failure));
      },
    );
  }, [jobId]);

  useEffect(() => {
    setJob(null);
    wasActive.current = false;
    load();
    return () => {
      requestId.current += 1;
    };
  }, [load]);

  const active = job !== null && isActiveJob(job.status);

  useEffect(() => {
    if (!active) return;
    wasActive.current = true;
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, load]);

  useEffect(() => {
    if (job !== null && !isActiveJob(job.status) && wasActive.current) {
      wasActive.current = false;
      onSettled();
    }
  }, [job, onSettled]);

  const cancel = useCallback(async () => {
    if (job === null || busy) return;
    const running = job.status === "leased" || job.status === "running";
    const question = running
      ? "Запросить отмену текущего рендера? ComfyUI prompt не будет прерван; " +
        "job завершится как failed (cancelled_by_user), новый prompt будет заблокирован до очистки очереди."
      : "Отменить ожидающую job?";
    if (!window.confirm(question)) return;
    setBusy(true);
    setActionError(null);
    try {
      setJob(await api.cancelJob(job.id, projectId));
    } catch (failure: unknown) {
      setActionError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }, [busy, job, projectId]);

  const retry = useCallback(async () => {
    if (job === null || busy) return;
    if (!window.confirm("Повторить job? Будет создана новая попытка; старый prompt не перезапускается.")) {
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      setJob(await api.retryJob(job.id, projectId));
    } catch (failure: unknown) {
      setActionError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }, [busy, job, projectId]);

  if (error !== null && job === null) {
    return (
      <section className="panel">
        <div className="panel__head">
          <h2>Рендер</h2>
        </div>
        <p className="alert" role="alert">
          {error}
        </p>
      </section>
    );
  }

  if (job === null) {
    return (
      <section className="panel">
        <div className="panel__head">
          <h2>Рендер</h2>
        </div>
        <p className="muted">Загрузка статуса job…</p>
      </section>
    );
  }

  const progress = job.last_event?.progress ?? null;
  const percent = progress === null ? null : Math.round(progress * 100);
  const elapsed = elapsedLabel(
    job.created_at,
    active ? new Date().toISOString() : job.updated_at,
  );
  const hint = jobStatusHint(job.status);
  const showCancel = canCancelJob(job.status);
  const showRetry = canRetryJob(job.status, job.attempts, job.max_attempts);
  const lease =
    job.lease_until !== null && active
      ? ` · lease до ${new Date(job.lease_until).toLocaleTimeString()}`
      : "";

  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Рендер</h2>
        <StatusBadge status={job.status} />
      </div>
      <div
        className="progress"
        role="progressbar"
        aria-valuenow={percent ?? 0}
        aria-label="Этап рендера"
      >
        <div
          className="progress__bar"
          style={{ width: `${percent ?? 0}%` }}
        />
      </div>
      <p className="muted">
        {percent === null
          ? active
            ? "прогресс ещё не поступал"
            : statusLabel(job.status)
          : `этап ${percent}%`}
        {job.last_event?.stage != null && ` · ${stageLabel(job.last_event.stage)}`}
        {` · попытка ${job.attempts} из ${job.max_attempts}`}
        {` · ${elapsed}`}
        {lease}
        {job.error_code !== null && ` · ${job.error_code}`}
      </p>
      {hint !== null && (
        <p className={isRecoveryRequired(job.status) ? "alert" : "muted"} role="status">
          {hint}
        </p>
      )}
      {actionError !== null && (
        <p className="alert" role="alert">
          {actionError}
        </p>
      )}
      {(showCancel || showRetry) && (
        <div className="actions">
          {showCancel && (
            <Button
              type="button"
              variant="secondary" size="sm"
              onClick={cancel}
              disabled={busy}
            >
              {job.status === "pending" || job.status === "retry_wait"
                ? "Отменить job"
                : "Запросить отмену"}
            </Button>
          )}
          {showRetry && (
            <Button
              type="button"
              variant="approve" size="sm"
              onClick={retry}
              disabled={busy}
            >
              Повторить job
            </Button>
          )}
        </div>
      )}
      <p className="muted mono">job {job.id.slice(0, 8)} · {statusLabel(job.status)}</p>
    </section>
  );
}
