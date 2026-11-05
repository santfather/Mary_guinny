"""WP-CLEANUP-01: безопасная очистка подтверждённых тестовых данных.

Код подготовлен в WP-CLEANUP-01 (AUDIT + BACKUP + DRY-RUN) и **не запускался**
против рабочей БД. Все операции — по явному allowlist, с проверкой предусловий,
точного числа затронутых строк и без физического удаления файлов (карантин).

Правила:

- artifacts: удаление только 7 UUID из `ARTIFACT_ALLOWLIST`; строка обязана быть
  `source='upload'` без `attempt_id`/`shot_composition_id`, без ссылок из других
  таблиц и без физического файла (иначе удаление осиротило бы реальный blob);
- workers: только перевод `status` в `RETIRED_WORKER_STATUS`; строки не удаляются,
  потому что на них ссылаются `render_attempts.worker_id`;
- файлы: только перемещение в карантин с предварительной и повторной проверкой
  SHA-256; защищённые ключи (в т.ч. рабочий WAV утверждённого `shot_audio`)
  отклоняются.

Коммит транзакции делает вызывающий код (CLI), функции модуля его не выполняют.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import build_engine

#: 7 подтверждённых тестовых artifacts (WP-STABILIZE-02 §5.5, категория 1).
ARTIFACT_ALLOWLIST: tuple[str, ...] = (
    "f96a8ac1-fe27-430e-86fe-1e875975df8d",  # note, 2026-11-04 13:41:33
    "664a4ed3-8384-4875-bcaf-6b2935b0c46d",  # 2026-11-05 13:50:26
    "43700996-731f-4b04-8da5-73dff7aca1b1",
    "d67ba348-7a7f-4165-be91-c66ac2a667a3",
    "003a365b-f449-4187-8d72-29164838582f",  # 13:50:27
    "02804e65-5182-4774-a99a-4916e00ee9ad",
    "e48fc3b3-d151-4f00-9474-8e53f01af778",
)

#: 4 stale worker records (WP-STABILIZE-02 §6).
WORKER_CANDIDATES: tuple[str, ...] = (
    "c450d6fc-f44d-41ab-8832-28a3bb99eb58",  # cleanup
    "838c5f5b-54f6-4137-a398-d68fac893e99",  # probe
    "b9db0845-9e0c-4f8f-8d2d-375b2b2b96a9",  # ltx-1
    "5ed15e92-a4aa-4fba-a7d6-befa20e81873",  # ltx-accept
)

#: Рабочая копия WAV утверждённого `shot_audio` 61b55fb1-515a-4e65-b1c4-4c27f9a534d0
#: (`reference_assets.metadata.work_storage_key`). Удалять и перемещать нельзя.
PROTECTED_STORAGE_KEYS: frozenset[str] = frozenset(
    {"blobs/20/201bc4b0bd3a8a6785b292f46bc802d0b5ecc558706b9bd3c0245adb6b89d0f4.wav"}
)

#: Единственные файлы, которые разрешено перемещать в карантин.
QUARANTINE_ALLOWLIST: tuple[str, ...] = ("blobs/.DS_Store", ".DS_Store")

#: Строка, которую оператор обязан передать для любой операции изменения.
CONFIRMATION = "CLEANUP 7 ARTIFACTS"

RETIRED_WORKER_STATUS = "retired"

ALLOWED_ARTIFACT_KINDS = frozenset({"note", "project_audio"})
TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "cancelled", "canceled"})


class CleanupBlocked(RuntimeError):
    """Предусловие не выполнено: изменение не выполнено, БД не тронута."""


@dataclass(frozen=True)
class ArtifactPlan:
    id: str
    exists: bool
    kind: str | None
    source: str | None
    storage_key: str | None
    bytes: int | None
    created_at: str | None
    file_exists: bool
    references: dict[str, int] = field(default_factory=dict)

    @property
    def blockers(self) -> list[str]:
        problems: list[str] = []
        if not self.exists:
            problems.append("artifact_not_found")
        if self.exists and self.source != "upload":
            problems.append(f"unexpected_source:{self.source}")
        if self.exists and self.kind not in ALLOWED_ARTIFACT_KINDS:
            problems.append(f"unexpected_kind:{self.kind}")
        if self.references:
            problems.append("referenced:" + ",".join(sorted(self.references)))
        if self.file_exists:
            problems.append("physical_file_exists")
        return problems

    @property
    def deletable(self) -> bool:
        return not self.blockers


@dataclass(frozen=True)
class WorkerPlan:
    id: str
    name: str | None
    exists: bool
    status: str | None
    last_seen_at: str | None
    attempts: int
    open_jobs: int

    @property
    def blockers(self) -> list[str]:
        problems: list[str] = []
        if not self.exists:
            problems.append("worker_not_found")
        if self.open_jobs:
            problems.append(f"open_jobs:{self.open_jobs}")
        return problems

    @property
    def retire_allowed(self) -> bool:
        return not self.blockers


@dataclass(frozen=True)
class FilePlan:
    relative: str
    exists: bool
    bytes: int | None
    sha256: str | None
    protected: bool
    allowlisted: bool

    @property
    def blockers(self) -> list[str]:
        problems: list[str] = []
        if self.protected:
            problems.append("protected_storage_key")
        if not self.allowlisted:
            problems.append("not_in_quarantine_allowlist")
        if not self.exists:
            problems.append("file_not_found")
        return problems

    @property
    def movable(self) -> bool:
        return not self.blockers


def _public_tables(session: Session) -> list[str]:
    rows = session.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
        )
    ).scalars()
    return list(rows)


def reference_counts(session: Session, artifact_id: str, *, tables: list[str] | None = None) -> dict[str, int]:
    """Все строки любых таблиц (кроме `artifacts`), где встречается UUID."""

    found: dict[str, int] = {}
    pattern = f"%{artifact_id}%"
    for table in tables or _public_tables(session):
        if table == "artifacts":
            continue
        count = session.execute(
            text(f'SELECT count(*) FROM public."{table}" t WHERE row_to_json(t)::text LIKE :pattern'),
            {"pattern": pattern},
        ).scalar_one()
        if count:
            found[table] = int(count)
    return found


def artifact_plan(
    session: Session,
    *,
    allowlist: tuple[str, ...] = ARTIFACT_ALLOWLIST,
    storage_root: Path,
) -> list[ArtifactPlan]:
    """План по artifacts: только чтение, ничего не меняет."""

    tables = _public_tables(session)
    rows = session.execute(
        text(
            "SELECT id::text AS id, source, kind, storage_key, bytes, created_at::text AS created_at "
            "FROM artifacts WHERE id::text = ANY(:ids)"
        ),
        {"ids": list(allowlist)},
    ).mappings()
    by_id = {row["id"]: row for row in rows}

    plans: list[ArtifactPlan] = []
    for artifact_id in allowlist:
        row = by_id.get(artifact_id)
        if row is None:
            plans.append(
                ArtifactPlan(
                    id=artifact_id,
                    exists=False,
                    kind=None,
                    source=None,
                    storage_key=None,
                    bytes=None,
                    created_at=None,
                    file_exists=False,
                )
            )
            continue
        path = storage_root / row["storage_key"]
        plans.append(
            ArtifactPlan(
                id=artifact_id,
                exists=True,
                kind=row["kind"],
                source=row["source"],
                storage_key=row["storage_key"],
                bytes=int(row["bytes"]),
                created_at=row["created_at"],
                file_exists=path.exists(),
                references=reference_counts(session, artifact_id, tables=tables),
            )
        )
    return plans


@dataclass(frozen=True)
class ArtifactDeletion:
    deleted: list[str]
    expected: int


def execute_artifacts(
    session: Session,
    *,
    allowlist: tuple[str, ...] = ARTIFACT_ALLOWLIST,
    storage_root: Path,
    confirmation: str,
) -> ArtifactDeletion:
    """Транзакционное удаление строго по allowlist с проверкой числа строк."""

    _require_confirmation(confirmation)
    plans = artifact_plan(session, allowlist=allowlist, storage_root=storage_root)
    blocked = {plan.id: plan.blockers for plan in plans if not plan.deletable}
    if blocked:
        raise CleanupBlocked(json.dumps({"blocked": blocked}, ensure_ascii=False))

    ids = [plan.id for plan in plans]
    deleted = list(
        session.execute(
            text("DELETE FROM artifacts WHERE id::text = ANY(:ids) RETURNING id::text"),
            {"ids": ids},
        ).scalars()
    )
    if sorted(deleted) != sorted(ids):
        session.rollback()
        raise CleanupBlocked(
            json.dumps(
                {
                    "deleted": sorted(deleted),
                    "expected": sorted(ids),
                    "reason": "affected_rows_mismatch",
                },
                ensure_ascii=False,
            )
        )
    return ArtifactDeletion(deleted=deleted, expected=len(ids))


def worker_plan(
    session: Session,
    *,
    candidates: tuple[str, ...] = WORKER_CANDIDATES,
) -> list[WorkerPlan]:
    """План по workers: только чтение. Строки не удаляются (FK из render_attempts)."""

    plans: list[WorkerPlan] = []
    for worker_id in candidates:
        row = session.execute(
            text(
                "SELECT id::text AS id, name, status, last_seen_at::text AS last_seen_at "
                "FROM workers WHERE id::text = :id"
            ),
            {"id": worker_id},
        ).mappings().first()
        if row is None:
            plans.append(
                WorkerPlan(
                    id=worker_id,
                    name=None,
                    exists=False,
                    status=None,
                    last_seen_at=None,
                    attempts=0,
                    open_jobs=0,
                )
            )
            continue
        attempts = session.execute(
            text("SELECT count(*) FROM render_attempts WHERE worker_id::text = :id"),
            {"id": worker_id},
        ).scalar_one()
        open_jobs = session.execute(
            text(
                "SELECT count(*) FROM jobs WHERE lease_owner = :name "
                "AND status NOT IN ('completed','failed','cancelled','canceled')"
            ),
            {"name": row["name"]},
        ).scalar_one()
        plans.append(
            WorkerPlan(
                id=row["id"],
                name=row["name"],
                exists=True,
                status=row["status"],
                last_seen_at=row["last_seen_at"],
                attempts=int(attempts),
                open_jobs=int(open_jobs),
            )
        )
    return plans


@dataclass(frozen=True)
class WorkerRetirement:
    changed: list[str]
    expected: int


def execute_workers(
    session: Session,
    *,
    candidates: tuple[str, ...] = WORKER_CANDIDATES,
    confirmation: str,
) -> WorkerRetirement:
    """Перевод stale workers в `retired`; удаление строк запрещено."""

    _require_confirmation(confirmation)
    plans = worker_plan(session, candidates=candidates)
    blocked = {plan.id: plan.blockers for plan in plans if not plan.retire_allowed}
    if blocked:
        raise CleanupBlocked(json.dumps({"blocked": blocked}, ensure_ascii=False))

    active = [plan.id for plan in plans if plan.status == "active"]
    changed = list(
        session.execute(
            text(
                "UPDATE workers SET status = :status "
                "WHERE id::text = ANY(:ids) AND status = 'active' RETURNING id::text"
            ),
            {"ids": active, "status": RETIRED_WORKER_STATUS},
        ).scalars()
    )
    if sorted(changed) != sorted(active):
        session.rollback()
        raise CleanupBlocked(
            json.dumps(
                {"changed": sorted(changed), "expected": sorted(active),
                 "reason": "affected_rows_mismatch"},
                ensure_ascii=False,
            )
        )
    return WorkerRetirement(changed=changed, expected=len(active))


def file_plan(
    storage_root: Path,
    relatives: tuple[str, ...] = QUARANTINE_ALLOWLIST,
) -> list[FilePlan]:
    plans: list[FilePlan] = []
    for relative in relatives:
        path = storage_root / relative
        if not path.is_file():
            plans.append(
                FilePlan(
                    relative=relative,
                    exists=False,
                    bytes=None,
                    sha256=None,
                    protected=relative in PROTECTED_STORAGE_KEYS,
                    allowlisted=relative in QUARANTINE_ALLOWLIST,
                )
            )
            continue
        plans.append(
            FilePlan(
                relative=relative,
                exists=True,
                bytes=path.stat().st_size,
                sha256=_sha256(path),
                protected=relative in PROTECTED_STORAGE_KEYS,
                allowlisted=relative in QUARANTINE_ALLOWLIST,
            )
        )
    return plans


@dataclass(frozen=True)
class QuarantinedFile:
    relative: str
    quarantine_path: str
    sha256: str
    bytes: int


def execute_quarantine(
    storage_root: Path,
    quarantine_root: Path,
    *,
    relatives: tuple[str, ...] = QUARANTINE_ALLOWLIST,
    confirmation: str,
) -> list[QuarantinedFile]:
    """Перемещение в карантин вместо удаления; SHA-256 сверяется до и после."""

    _require_confirmation(confirmation)
    plans = file_plan(storage_root, relatives)
    blocked = {plan.relative: plan.blockers for plan in plans if not plan.movable}
    if blocked:
        raise CleanupBlocked(json.dumps({"blocked": blocked}, ensure_ascii=False))

    moved: list[QuarantinedFile] = []
    for plan in plans:
        source = storage_root / plan.relative
        target = quarantine_root / plan.relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        after = _sha256(target)
        if after != plan.sha256:
            raise CleanupBlocked(
                json.dumps(
                    {"relative": plan.relative, "before": plan.sha256, "after": after,
                     "reason": "checksum_mismatch"},
                    ensure_ascii=False,
                )
            )
        moved.append(
            QuarantinedFile(
                relative=plan.relative,
                quarantine_path=str(target),
                sha256=after,
                bytes=int(plan.bytes or 0),
            )
        )

    index_path = quarantine_root / "quarantine-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
    index.append(
        {
            "quarantined_at": datetime.now(timezone.utc).isoformat(),
            "storage_root": str(storage_root),
            "files": [entry.__dict__ for entry in moved],
        }
    )
    index_path.write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
    return moved


def _require_confirmation(confirmation: str) -> None:
    if confirmation != CONFIRMATION:
        raise CleanupBlocked(
            json.dumps({"reason": "confirmation_mismatch", "expected": CONFIRMATION})
        )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _plan_payload(session: Session, storage_root: Path) -> dict:
    return {
        "artifacts": [plan.__dict__ | {"blockers": plan.blockers} for plan in
                      artifact_plan(session, storage_root=storage_root)],
        "workers": [plan.__dict__ | {"blockers": plan.blockers} for plan in worker_plan(session)],
        "files": [plan.__dict__ | {"blockers": plan.blockers} for plan in file_plan(storage_root)],
        "protected_storage_keys": sorted(PROTECTED_STORAGE_KEYS),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="WP-CLEANUP-01: план/исполнение очистки подтверждённых тестовых данных"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="только чтение (по умолчанию)")
    mode.add_argument("--execute-artifacts", action="store_true")
    mode.add_argument("--execute-workers", action="store_true")
    mode.add_argument("--quarantine-files", action="store_true")
    parser.add_argument("--confirm", default="", help=f'строка подтверждения: "{CONFIRMATION}"')
    parser.add_argument("--storage-root", default=None)
    parser.add_argument("--quarantine-root", default=None)
    args = parser.parse_args(argv)

    settings = Settings()
    storage_root = Path(args.storage_root) if args.storage_root else settings.storage_root
    payload: dict = {"mode": "plan"}

    engine = build_engine(settings)
    try:
        with Session(engine) as session:
            try:
                if args.execute_artifacts:
                    result = execute_artifacts(
                        session, storage_root=storage_root, confirmation=args.confirm
                    )
                    session.commit()
                    payload = {"mode": "execute-artifacts", "deleted": result.deleted}
                elif args.execute_workers:
                    result = execute_workers(session, confirmation=args.confirm)
                    session.commit()
                    payload = {"mode": "execute-workers", "changed": result.changed}
                elif args.quarantine_files:
                    quarantine_root = (
                        Path(args.quarantine_root)
                        if args.quarantine_root
                        else Path.home() / ".mary-studio" / "quarantine"
                        / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
                    )
                    moved = execute_quarantine(
                        storage_root, quarantine_root, confirmation=args.confirm
                    )
                    payload = {
                        "mode": "quarantine-files",
                        "moved": [entry.__dict__ for entry in moved],
                        "quarantine_root": str(quarantine_root),
                    }
                else:
                    payload = _plan_payload(session, storage_root)
            except CleanupBlocked as error:
                print(json.dumps({"blocked": json.loads(str(error))}, indent=1, ensure_ascii=False))
                return 2
    finally:
        engine.dispose()

    print(json.dumps(payload, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
