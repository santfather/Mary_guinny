import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { JobSummary } from "../api/types";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";

/** STAGE 3: очередь/история job проекта (read-only, без CLI). */
export function JobsPage({ projectId }: { projectId: string }) {
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const current = ++requestId.current;
    try {
      const data = await api.jobs(projectId, 100);
      if (current !== requestId.current) return;
      setJobs(data);
      setError(null);
    } catch (failure) {
      if (current !== requestId.current) return;
      setError(errorMessage(failure));
    }
  }, [projectId]);

  useEffect(() => {
    setJobs(null);
    setError(null);
    void load();
    return () => {
      requestId.current += 1;
    };
  }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => void load(), 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Очередь и история</h1>
          <p className="muted">
            Job проекта: статус, попытки, lease и ошибки. Обновление каждые 5 с.
          </p>
        </div>
        <Button variant="secondary" size="sm" type="button" onClick={() => void load()}>Обновить</Button>
      </header>

      {jobs === null && error === null && <StateView kind="loading" title="Загрузка job" />}
      {error !== null && jobs === null && (
        <StateView
          kind="error"
          title="Не удалось загрузить job"
          message={error}
          onRetry={() => void load()}
        />
      )}
      {error !== null && jobs !== null && <p className="alert" role="alert">{error}</p>}
      {jobs !== null && jobs.length === 0 && (
        <StateView kind="empty" title="Job нет" message="Здесь появятся запуски рендера и postprocess." />
      )}

      {jobs !== null && jobs.length > 0 && (() => {
        const active = jobs.filter((job) => ["pending", "leased", "running", "retry_wait", "cancel_requested"].includes(job.status));
        const visible = jobs.filter((job) => statusFilter === "" || job.status === statusFilter);
        return (
          <>
            {active.length > 0 && (
              <section className="panel">
                <div className="panel__head"><h2>Сейчас</h2><span className="muted">{active.length} активных</span></div>
                <div className="jobs-current">
                  {active.map((job) => (
                    <article className="job-current" key={job.id}>
                      <div className="list__meta"><strong className="mono">job {job.id.slice(0, 8)}</strong><span title={job.status === "lease_expired" ? "Задача вернётся в очередь автоматически" : undefined}><StatusBadge status={job.status} /></span></div>
                      <p className="muted">{job.kind} · попытка {job.attempts}/{job.max_attempts}{job.shot_id !== null && <> · <a href={`#/shots/${job.shot_id}`}>шот</a></>}</p>
                      <div className="progress"><div className="progress__bar" style={{ width: `${Math.min(100, (job.attempts / Math.max(1, job.max_attempts)) * 100)}%` }} /></div>
                      <div className="actions"><Button variant="danger" size="sm" type="button" onClick={() => { if (window.confirm("Отменить job?")) void api.cancelJob(job.id, projectId).then(() => void load()); }}>Отменить</Button></div>
                    </article>
                  ))}
                </div>
              </section>
            )}
            <section className="panel">
              <div className="panel__head"><h2>История</h2>
                <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Фильтр по статусу">
                  <option value="">Все статусы</option>
                  {[...new Set(jobs.map((job) => job.status))].map((status) => <option key={status} value={status}>{status}</option>)}
                </select>
              </div>
              <ul className="list">
          {visible.map((job) => (
            <li key={job.id}>
              <div className="list__item">
                <div className="list__main">
                  <strong className="mono">job {job.id.slice(0, 8)}</strong>
                  <span className="muted">
                    {job.kind} · попытка {job.attempts}/{job.max_attempts}
                    {job.shot_id !== null && (
                      <>
                        {" · "}
                        <a href={`#/shots/${job.shot_id}`}>шот</a>
                      </>
                    )}
                    {job.error_code !== null && ` · ${job.error_code}`}
                    {job.lease_until !== null &&
                      ` · lease до ${new Date(job.lease_until).toLocaleTimeString()}`}
                  </span>
                </div>
                <span title={job.status === "lease_expired" ? "Задача вернётся в очередь автоматически" : undefined}><StatusBadge status={job.status} /></span>
              </div>
            </li>
          ))}
              </ul>
            </section>
          </>
        );
      })()}
    </section>
  );
}
