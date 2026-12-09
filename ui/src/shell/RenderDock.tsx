import { useEffect, useState } from "react";

import { api } from "../api/client";

import type { JobDetail, RenderAgentStatus, ShotDetail } from "../api/types";
import { Icon } from "../ui/icons";

function memoryLabel(mb: number | null | undefined): string {
  if (mb == null) return "—";
  return `${(mb / 1024).toFixed(1)} GB`;
}

export function RenderDock({ data, error, onOpenMenu }: {
  data: RenderAgentStatus | null;
  error: string | null;
  onOpenMenu: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [job, setJob] = useState<JobDetail | null>(null);
  const [shot, setShot] = useState<ShotDetail | null>(null);
  const online = data?.worker_online === true && !data.stale;
  const rendering = data?.rendering === true;
  const queue = data?.queue;
  const pending = (queue?.active_render_jobs ?? 0) + (queue?.pending_render_jobs ?? 0);
  const state = error !== null ? "offline" : rendering ? "rendering" : online ? "online" : "offline";
  const thermal = data?.thermal.state ?? "unknown";
  const memory = data?.memory;

  useEffect(() => {
    const jobId = data?.current_job_id;
    if (jobId === null || jobId === undefined) { setJob(null); setShot(null); return; }
    let active = true;
    api.job(jobId).then(async (next) => {
      if (!active) return;
      setJob(next);
      if (next.shot_id !== null) {
        const detail = await api.shot(next.shot_id).catch(() => null);
        if (active) setShot(detail);
      }
    }, () => { if (active) setJob(null); });
    return () => { active = false; };
  }, [data?.current_job_id]);

  return (
    <section className={`ms-dock ${open ? "is-open" : ""}`} aria-label="Пульт рендера">
      <button type="button" className="ms-dock__mobile" onClick={onOpenMenu} aria-label="Открыть меню"><Icon name="menu" size={16} /></button>
      <span className={`ms-dock__lamp ms-dock__lamp--${state}`} aria-hidden="true" />
      <div className="ms-dock__summary">
        <strong>{state === "offline" ? "Воркер офлайн" : rendering ? "Идёт рендер" : "Воркер онлайн"}</strong>
        <span>{data?.profile ?? "профиль не задан"} · {thermal === "unknown" ? "термо —" : `термо ${thermal}`}</span>
      </div>
      <div className="ms-dock__task">
        {rendering && data?.current_job_id !== null && data?.current_job_id !== undefined ? (
          shot !== null ? (
            <a href={`#/shots/${shot.id}`}>Шот {shot.sequence_no} · {job?.last_event?.stage ?? "в работе"}{job?.last_event?.progress != null ? ` ${Math.round(job.last_event.progress * 100)}%` : ""}</a>
          ) : (
            <a href="#/jobs">задача {data.current_job_id.slice(0, 8)} · прогресс в очереди</a>
          )
        ) : pending > 0 ? (
          <a href="#/jobs">в очереди: {pending}</a>
        ) : (
          <span>очередь пуста</span>
        )}
      </div>
      <div className="ms-dock__stats">
        <span title="Доступная память"><Icon name="cpu" size={13} /> {memoryLabel(memory?.available_mb)}</span>
        <button type="button" className="ms-dock__toggle" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
          {open ? "Свернуть" : "Подробнее"} <Icon name="chevron" size={14} />
        </button>
      </div>
      {open && (
        <div className="ms-dock__panel">
          <div><span>Воркер</span><strong>{data?.worker ?? "—"}</strong></div>
          <div><span>Профиль</span><strong>{data?.profile ?? "—"}</strong></div>
          <div><span>Память</span><strong>{memoryLabel(memory?.available_mb)} свободно</strong></div>
          <div><span>Swap</span><strong>{memoryLabel(memory?.swap_used_mb)}</strong></div>
          <div><span>Очередь</span><strong>{pending}</strong></div>
          <div><span>Термо</span><strong>{thermal}</strong></div>
          {data?.admission.reason != null && <p className="ms-dock__reason">{data.admission.reason}</p>}
          {job?.status === "lease_expired" && <p className="ms-dock__reason">Задача вернётся в очередь автоматически</p>}
        </div>
      )}
    </section>
  );
}
