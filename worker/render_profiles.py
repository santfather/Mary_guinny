"""WP-LTX-FAST-01: explicit LTX render profiles for the existing worker.

A job without `render_profile` resolves to `DEFAULT_PROFILE` (`bf16`,
distilled 8+3 with low_ram=true and BF16 internals; DECISIONS §4.33,
previously `safe` per §4.31). `baseline` keeps the
pre-existing distilled/low_ram=false/8+3 flow but must now be requested
explicitly. Unsupported parameters must fail before a GPU job is queued.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Any

PROFILE_NAMES = ("baseline", "safe", "bf16", "fast", "quality", "experimental")

# DECISIONS §4.33: BF16 default after human A/B approval (2026-12-07);
# memory-safe like `safe` (§4.31). `baseline` (low_ram=false) is
# memory-unsafe for 97 frames on 18 GiB. Requires LTX2_COMPUTE_DTYPE=bfloat16
# in the ComfyUI process (mary.sh sets it by default).
DEFAULT_PROFILE = "bf16"
DEFAULT_PROFILE_ENV = "MARY_LTX_DEFAULT_PROFILE"


class ProfileError(ValueError):
    """Unknown profile or unsupported combination."""


@dataclass(frozen=True)
class RenderProfile:
    name: str
    pipeline_type: str
    low_ram: bool
    stage1_steps: int
    stage2_steps: int
    teacache: bool
    compute_dtype: str | None
    description: str

    def as_parameters(self) -> dict[str, Any]:
        return asdict(self)


# Values are intentionally conservative until the GPU matrix is complete.
# `baseline` is byte-for-byte behaviour-compatible with the old workflow
# (explicit opt-in only since DECISIONS §4.31).
PROFILES: dict[str, RenderProfile] = {
    "baseline": RenderProfile(
        name="baseline",
        pipeline_type="distilled",
        low_ram=False,
        stage1_steps=8,
        stage2_steps=3,
        teacache=False,
        compute_dtype=None,
        description="legacy distilled 8+3, low_ram=false",
    ),
    "safe": RenderProfile(
        name="safe",
        pipeline_type="distilled",
        low_ram=True,
        stage1_steps=8,
        stage2_steps=3,
        teacache=False,
        compute_dtype=None,
        description="measured memory-safe distilled 8+3 with block streaming",
    ),
    "bf16": RenderProfile(
        name="bf16",
        pipeline_type="distilled",
        low_ram=True,
        stage1_steps=8,
        stage2_steps=3,
        teacache=False,
        compute_dtype="bfloat16",
        description="measured SAFE 8+3 with BF16 attention/FFN internals; default (§4.33), ComfyUI env required",
    ),
    "fast": RenderProfile(
        name="fast",
        pipeline_type="distilled",
        low_ram=True,
        stage1_steps=8,
        stage2_steps=2,
        teacache=False,
        compute_dtype=None,
        description="measured distilled 8+2; minor quality regression, needs human approval",
    ),
    "quality": RenderProfile(
        name="quality",
        pipeline_type="two_stage",
        low_ram=True,
        stage1_steps=30,
        stage2_steps=3,
        teacache=False,
        compute_dtype=None,
        description="two-stage 30+3; NOT GPU-validated in this WP",
    ),
    "experimental": RenderProfile(
        name="experimental",
        pipeline_type="two_stage",
        low_ram=True,
        stage1_steps=15,
        stage2_steps=3,
        teacache=True,
        compute_dtype="float16",
        description="two-stage 15+3, streaming, FP16 compute env required",
    ),
}


def default_profile_name() -> str:
    """Profile for jobs without `render_profile`: env override or `DEFAULT_PROFILE`."""

    return os.environ.get(DEFAULT_PROFILE_ENV) or DEFAULT_PROFILE


def resolve_profile(name: str | None) -> RenderProfile:
    if name is None or name == "":
        # Deployment may override the default for unlabelled jobs via
        # MARY_LTX_DEFAULT_PROFILE (e.g. `baseline` to restore low_ram=false).
        name = default_profile_name()
    profile = PROFILES.get(name)
    if profile is None:
        raise ProfileError(f"unknown render_profile: {name!r}; expected one of {PROFILE_NAMES}")
    return profile


def apply_profile(template: dict[str, Any], profile: RenderProfile) -> dict[str, Any]:
    """Return a copy of the API workflow with profile-controlled node inputs."""

    from copy import deepcopy

    workflow = deepcopy(template)
    loader_ids = [
        node_id
        for node_id, node in workflow.items()
        if isinstance(node, dict) and node.get("class_type") == "LTX2MLXModelLoader"
    ]
    generate_ids = [
        node_id
        for node_id, node in workflow.items()
        if isinstance(node, dict) and node.get("class_type") == "LTX2MLXGenerate"
    ]
    if len(loader_ids) != 1 or len(generate_ids) != 1:
        raise ProfileError("workflow must contain exactly one LTX2MLXModelLoader and LTX2MLXGenerate")
    loader = workflow[loader_ids[0]]["inputs"]
    generate = workflow[generate_ids[0]]["inputs"]
    loader["pipeline_type"] = profile.pipeline_type
    loader["low_ram"] = profile.low_ram
    generate["stage1_steps"] = profile.stage1_steps
    generate["stage2_steps"] = profile.stage2_steps
    generate["enable_teacache"] = profile.teacache
    return workflow


def validate_for_pipeline(profile: RenderProfile) -> None:
    if profile.teacache and profile.pipeline_type == "distilled":
        raise ProfileError("TeaCache is not used by the distilled pipeline")
    if profile.compute_dtype is not None and profile.compute_dtype not in ("float16", "bfloat16"):
        raise ProfileError(f"unsupported compute dtype: {profile.compute_dtype}")
