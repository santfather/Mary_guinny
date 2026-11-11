"""STAGE 3: read-only diagnostics for missing audio blobs.

Не удаляет и не восстанавливает файлы. Печатает counts/bytes по проектам и
storage_key отсутствующих audio-артефактов; пригодно для backup/restore-check.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import build_engine
from app.models import Artifact
from app.storage import BlobStore, StorageError


def diagnose(settings: Settings | None = None) -> dict[str, object]:
    settings = settings or Settings()
    store = BlobStore(settings.storage_root)
    engine = build_engine(settings)
    totals = {"audio_artifacts": 0, "missing": 0, "missing_bytes": 0}
    by_project: dict[str, dict[str, int]] = defaultdict(
        lambda: {"audio_artifacts": 0, "missing": 0, "missing_bytes": 0}
    )
    missing: list[dict[str, object]] = []
    try:
        with Session(engine) as session:
            artifacts = list(
                session.scalars(
                    select(Artifact).where(Artifact.mime_type.like("audio/%"))
                )
            )
            for artifact in artifacts:
                metadata = artifact.metadata_json or {}
                project_id = str(metadata.get("project_id") or "unscoped")
                bucket = by_project[project_id]
                totals["audio_artifacts"] += 1
                bucket["audio_artifacts"] += 1
                try:
                    path = store.resolve(artifact.storage_key)
                except StorageError:
                    path = None
                if path is None or not path.is_file():
                    totals["missing"] += 1
                    totals["missing_bytes"] += int(artifact.bytes or 0)
                    bucket["missing"] += 1
                    bucket["missing_bytes"] += int(artifact.bytes or 0)
                    missing.append(
                        {
                            "artifact_id": str(artifact.id),
                            "project_id": project_id,
                            "storage_key": artifact.storage_key,
                            "bytes": artifact.bytes,
                            "mime_type": artifact.mime_type,
                        }
                    )
    finally:
        engine.dispose()
    return {
        "schema": 1,
        "totals": totals,
        "by_project": dict(sorted(by_project.items())),
        "missing": missing,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only missing audio diagnostics")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args(argv)
    result = diagnose()
    if args.json:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    else:
        totals = result["totals"]
        print(
            f"audio artifacts: {totals['audio_artifacts']}; "
            f"missing: {totals['missing']}; missing bytes: {totals['missing_bytes']}"
        )
        for project, counts in result["by_project"].items():
            print(
                f"  {project}: {counts['missing']}/{counts['audio_artifacts']} missing,"
                f" {counts['missing_bytes']} bytes"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
