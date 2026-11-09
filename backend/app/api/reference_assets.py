from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.api.deps import get_session, get_store
from app.api.schemas import ReferenceMetaUpdate, ReferenceOut
from app.models import ReferenceAsset
from app.storage import BlobStore, StorageError

router = APIRouter(prefix="/api/reference-assets", tags=["reference-assets"])

_REVIEW_TRANSITIONS = {
    "approve": {"draft", "rejected"},
    "reject": {"draft", "approved"},
}

_OWNER_FIELDS = ("character_id", "location_id", "prop_id")


def _clear_other_primary(session: Session, asset: ReferenceAsset) -> None:
    """Основной референс у владельца один.

    Утверждённые строки неизменяемы (S15), поэтому их role не трогаем: после
    approve выбранный основной закрепляется за своим владельцем.
    """

    owner_field = next(
        (field for field in _OWNER_FIELDS if getattr(asset, field) is not None), None
    )
    if owner_field is None:
        return
    others = session.scalars(
        select(ReferenceAsset).where(
            ReferenceAsset.project_id == asset.project_id,
            getattr(ReferenceAsset, owner_field) == getattr(asset, owner_field),
            ReferenceAsset.id != asset.id,
            ReferenceAsset.role == "primary",
            ReferenceAsset.status.in_(("draft", "rejected")),
        )
    )
    for other in others:
        other.role = None


def _require_asset(session: Session, asset_id: uuid.UUID) -> ReferenceAsset:
    asset = session.get(ReferenceAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="reference asset not found")
    return asset


@router.get("/{asset_id}", response_model=ReferenceOut)
def get_reference_asset(
    asset_id: uuid.UUID,
    session: Session = Depends(get_session),
) -> ReferenceOut:
    return ReferenceOut.from_asset(_require_asset(session, asset_id))


@router.get("/{asset_id}/content")
def download_reference_asset(
    asset_id: uuid.UUID,
    session: Session = Depends(get_session),
    store: BlobStore = Depends(get_store),
) -> FileResponse:
    asset = _require_asset(session, asset_id)
    storage_key = asset.storage_key
    mime_type = asset.mime_type

    try:
        path = store.resolve(storage_key)
    except StorageError as error:
        raise HTTPException(status_code=500, detail=f"invalid storage_key: {error}") from error
    if not path.is_file():
        raise HTTPException(status_code=404, detail="reference content is missing")
    return FileResponse(path, media_type=mime_type)


def _review(
    session: Session,
    asset_id: uuid.UUID,
    action: str,
    target_status: str,
    *,
    project_id: uuid.UUID | None = None,
) -> ReferenceOut:
    asset = _require_asset(session, asset_id)
    if project_id is not None and asset.project_id != project_id:
        raise HTTPException(status_code=404, detail="reference asset not found")
    if asset.status == target_status:
        return ReferenceOut.from_asset(asset)
    if asset.status not in _REVIEW_TRANSITIONS[action]:
        raise HTTPException(
            status_code=409,
            detail=f"cannot {action} reference in status '{asset.status}'",
        )

    asset.status = target_status
    if target_status == "approved":
        asset.approved_at = datetime.now(timezone.utc)
    try:
        session.commit()
    except DBAPIError as error:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="database rejected the reference transition"
        ) from error
    session.refresh(asset)
    return ReferenceOut.from_asset(asset)


@router.patch("/{asset_id}", response_model=ReferenceOut)
def update_reference_asset(
    asset_id: uuid.UUID,
    payload: ReferenceMetaUpdate,
    project_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
) -> ReferenceOut:
    """Разметка до утверждения; approved-референс неизменяем (S15)."""

    asset = _require_asset(session, asset_id)
    if project_id is not None and asset.project_id != project_id:
        raise HTTPException(status_code=404, detail="reference asset not found")
    if asset.status not in {"draft", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail=f"cannot relabel reference in status '{asset.status}'",
        )
    fields = payload.model_fields_set
    if "multi_view" in fields:
        # WP-M6: пометка многоракурсной карточки живёт в metadata, роль не трогаем.
        metadata = dict(asset.metadata_json or {})
        if payload.multi_view:
            metadata["multi_view"] = True
        else:
            metadata.pop("multi_view", None)
        asset.metadata_json = metadata
    for field in fields - {"multi_view"}:
        setattr(asset, field, getattr(payload, field))
    if asset.role == "primary":
        _clear_other_primary(session, asset)
    session.commit()
    session.refresh(asset)
    return ReferenceOut.from_asset(asset)


@router.post("/{asset_id}/approve", response_model=ReferenceOut)
def approve_reference_asset(
    asset_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
) -> ReferenceOut:
    return _review(
        session, asset_id, "approve", "approved", project_id=project_id
    )


@router.post("/{asset_id}/reject", response_model=ReferenceOut)
def reject_reference_asset(
    asset_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
) -> ReferenceOut:
    return _review(
        session, asset_id, "reject", "rejected", project_id=project_id
    )
