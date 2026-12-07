"""WP-LTX-FAST-01: explicit profile mapping and unsupported-combination guards."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from worker.render_profiles import (
    DEFAULT_PROFILE,
    PROFILES,
    ProfileError,
    apply_profile,
    resolve_profile,
    validate_for_pipeline,
)

WORKFLOW = Path(__file__).resolve().parent.parent / "comfyui-workflows" / "ltx23_mlx_q4_i2v.api.json"


def _template() -> dict:
    return json.loads(WORKFLOW.read_text())


def test_default_profile_is_bf16_and_memory_safe(monkeypatch) -> None:
    # DECISIONS §4.33: job без render_profile получает `bf16` (low_ram=true).
    monkeypatch.delenv("MARY_LTX_DEFAULT_PROFILE", raising=False)
    assert DEFAULT_PROFILE == "bf16"
    profile = resolve_profile(None)
    assert profile.name == "bf16"
    assert profile.compute_dtype == "bfloat16"
    assert (profile.pipeline_type, profile.low_ram) == ("distilled", True)
    assert (profile.stage1_steps, profile.stage2_steps, profile.teacache) == (8, 3, False)
    assert resolve_profile("").name == "bf16"


def test_baseline_preserves_legacy_defaults_when_explicit() -> None:
    profile = resolve_profile("baseline")
    assert profile.name == "baseline"
    assert (profile.pipeline_type, profile.low_ram) == ("distilled", False)
    assert (profile.stage1_steps, profile.stage2_steps, profile.teacache) == (8, 3, False)


def test_fast_and_quality_profiles_are_explicit() -> None:
    assert PROFILES["fast"].pipeline_type == "distilled"
    assert PROFILES["fast"].low_ram is True
    assert PROFILES["fast"].stage1_steps == 8
    assert PROFILES["fast"].stage2_steps == 2
    assert PROFILES["safe"].low_ram is True
    assert PROFILES["bf16"].compute_dtype == "bfloat16"
    assert PROFILES["bf16"].low_ram is True
    assert PROFILES["quality"].pipeline_type == "two_stage"
    assert PROFILES["quality"].teacache is False
    assert PROFILES["experimental"].teacache is True
    assert PROFILES["experimental"].compute_dtype == "float16"


def test_default_profile_can_be_selected_explicitly(monkeypatch) -> None:
    monkeypatch.setenv("MARY_LTX_DEFAULT_PROFILE", "baseline")
    assert resolve_profile(None).name == "baseline"
    monkeypatch.setenv("MARY_LTX_DEFAULT_PROFILE", "safe")
    assert resolve_profile(None).name == "safe"
    monkeypatch.setenv("MARY_LTX_DEFAULT_PROFILE", "unknown")
    with pytest.raises(ProfileError):
        resolve_profile(None)


def test_unknown_profile_fails_closed() -> None:
    with pytest.raises(ProfileError):
        resolve_profile("turbo")


def test_apply_profile_sets_node_inputs_without_mutating_template() -> None:
    template = _template()
    before = json.dumps(template, sort_keys=True)
    workflow = apply_profile(template, PROFILES["fast"])
    generate = next(n for n in workflow.values() if n.get("class_type") == "LTX2MLXGenerate")
    loader = next(n for n in workflow.values() if n.get("class_type") == "LTX2MLXModelLoader")
    assert generate["inputs"]["stage1_steps"] == 8
    assert generate["inputs"]["stage2_steps"] == 2
    assert generate["inputs"]["enable_teacache"] is False
    assert loader["inputs"]["low_ram"] is True
    assert loader["inputs"]["pipeline_type"] == "distilled"
    assert json.dumps(template, sort_keys=True) == before


def test_teacache_distilled_is_rejected() -> None:
    from worker.render_profiles import RenderProfile

    profile = RenderProfile(
        name="bad",
        pipeline_type="distilled",
        low_ram=False,
        stage1_steps=8,
        stage2_steps=3,
        teacache=True,
        compute_dtype=None,
        description="bad",
    )
    with pytest.raises(ProfileError):
        validate_for_pipeline(profile)
