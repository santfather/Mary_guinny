"""STAGE 2: ограниченный reaper lease/attempt (A-01).

Reaper не перезапускает job и не создаёт новый prompt. Он переводит просроченный
lease в `lease_expired` и только после grace-периода закрывает осиротевший
running-attempt. Это сохраняет WP-M4 recovery тем же worker_name, но исключает
вечный running attempt.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.worker import _append_event, _expire_leases
from app.models import Job, RenderAttempt


def close_unrecovered_attempts(session: Session, grace_s: float) -> int:
    threshold = datetime.now(timezone.utc) - timedelta(seconds=max(0.0, grace_s))
    jobs = list(
        session.scalars(
            select(Job).where(
                Job.status == "lease_expired",
                Job.updated_at < threshold,
            )
        )
    )
    closed = 0
    for job in jobs:
        for attempt in session.scalars(
            select(RenderAttempt).where(
                RenderAttempt.job_id == job.id,
                RenderAttempt.status == "running",
            )
        ):
            attempt.status = "failed"
            attempt.parameters = {
                **(attempt.parameters or {}),
                "lease_expired": True,
                "unrecovered": True,
                "error_code": "lease_expired_unrecovered",
            }
            closed += 1
    return closed


def reap_once(engine: Engine, *, grace_s: float = 600.0) -> int:
    with Session(engine) as session:
        expired = _expire_leases(session)
        closed = close_unrecovered_attempts(session, grace_s)
        if expired or closed:
            session.commit()
        else:
            session.rollback()
    return expired + closed


async def reaper_loop(
    engine: Engine, interval_s: float, *, grace_s: float = 600.0
) -> None:
    interval = max(5.0, float(interval_s))
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(reap_once, engine, grace_s=grace_s)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - reaper не должен падать навсегда
            print(f"warning: lease reaper: {error}")
