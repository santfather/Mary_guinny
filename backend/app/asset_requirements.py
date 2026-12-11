"""Hints for the reference assets a scene/shot needs (WP-DIRECTION... 1b).

Pure function: it neither creates nor modifies assets. The plan's explicit
references are authoritative; a scene-level fallback lists the roles visible in
the plan (character/location/prop/style). `has_reference` compares the role and
name against the project's already approved/linked references.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.planner import REFERENCE_ROLES


@dataclass(frozen=True)
class AssetNeed:
    role: str
    name: str
    reason: str
    has_reference: bool


def _norm(value: object) -> str:
    return str(value or "").strip().casefold()


def suggest_assets(
    scene_name: str,
    plan: dict[str, Any] | None,
    existing: list[dict[str, Any]] | None = None,
) -> list[AssetNeed]:
    """List required roles from a plan, marking matching existing references."""
    refs = existing or []
    plan_refs = (plan or {}).get("references")
    needs: list[AssetNeed] = []
    if isinstance(plan_refs, list):
        for item in plan_refs:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "")
            if role not in REFERENCE_ROLES:
                continue
            name = str(item.get("alias") or item.get("name") or role)
            match = any(
                _norm(ref.get("role")) == role and _norm(ref.get("name")) == _norm(name)
                for ref in refs
                if isinstance(ref, dict)
            )
            needs.append(
                AssetNeed(
                    role=role,
                    name=name,
                    reason=f"plan reference for {scene_name}",
                    has_reference=match,
                )
            )
    if not needs:
        # A plan without explicit refs still needs a character and a location;
        # style is added only if the caller's plan declares it.
        for role in ("character", "location"):
            needs.append(
                AssetNeed(role, scene_name, f"scene-level {role} hint", False)
            )
    return needs
