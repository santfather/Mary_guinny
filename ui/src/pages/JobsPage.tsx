import { useEffect } from "react";

import { api } from "../api/client";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";

/** STAGE 3: очередь/история job проекта (read-only, без CLI). */
export function JobsPage({ projectId }: { projectId: string }) {
  const jobs = useAsync(() => api.jobs(projectId, 100), [projectId]);

  useEffect(() => {
    const timer = window.setInterval(jobs.reload, 5000);
    return () => window.clearInterval(timer);
  }, [jobs.reload]);

  const data = jobs.state.status === "ready" ? jobs.state.data : [];

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Очередь и история</h1>
          <p className="muted">
            Job проекта: статус, попытки, lease и ошибки. Обновление каждые 5 с.
          </p>
        </div>
        <button className="button button--small" type="button" onClick={jobs.reload}>
          Обновить
        </button>
      </header>

      {jobs.state.status === "loading" && <StateView kind="loading" title="Загрузка job" />}
      {jobs.state.status === "error" && (
        <StateView
          kind="error"
          title="Не удалось загрузить job"
          message={jobs.state.error.message}
          onRetry={jobs.reload}
        />
      )}
      {jobs.state.status === "ready" && data.length === 0 && (
        <StateView kind="empty" title="Job нет" message="Здесь появятся запуски рендера и postprocess." />
      )}

      {data.length > 0 && (
        <ul className="list">
          {data.map((job) => (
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
                <StatusBadge status={job.status} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
