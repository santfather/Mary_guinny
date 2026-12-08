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

      {jobs !== null && jobs.length > 0 && (
        <ul className="list">
          {jobs.map((job) => (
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
