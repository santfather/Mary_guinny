"""WP-LTX-MEM-02: reproducible, idempotent runtime patch."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/apply_ltx_runtime_patch.py"
spec = importlib.util.spec_from_file_location("ltx_runtime_patch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)
UPSTREAM = Path(__file__).resolve().parent.parent / "runtime/ComfyUI/custom_nodes/comfyui-ltx2-mlx/nodes/generate.py.bak-wp-ltx-fast-01"
# `runtime/` исключён из Git (локальная копия ComfyUI). Без неё, например в CI,
# тесты на исходном тексте ноды пропускаются с явной причиной; на Mac они идут.
needs_upstream = pytest.mark.skipif(
    not UPSTREAM.is_file(),
    reason="нет локального runtime/ComfyUI (исходник comfyui-ltx2-mlx вне Git)",
)


@needs_upstream
def test_patch_is_exact_and_idempotent(tmp_path: Path) -> None:
    target = tmp_path / "generate.py"
    target.write_text(UPSTREAM.read_text())
    assert not mod.is_patched(target.read_text())
    mod.apply_path(target, tmp_path / "backup.py")
    patched = target.read_text()
    assert mod.is_patched(patched)
    assert "stage1_steps" in patched
    assert "stage2_steps" in patched
    assert "enable_teacache" in patched
    assert mod.apply_path(target, tmp_path / "backup.py") == "already-patched"


@needs_upstream
def test_rollback_restores_upstream(tmp_path: Path) -> None:
    target = tmp_path / "generate.py"
    original = UPSTREAM.read_text()
    target.write_text(original)
    mod.apply_path(target, tmp_path / "backup.py")
    mod.rollback_path(target, tmp_path / "backup.py")
    assert target.read_text() == original


@needs_upstream
def test_unknown_or_partial_upstream_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        mod.patch_text("not a known node")
    partial = UPSTREAM.read_text().replace(mod.ORIGINAL_INPUT, mod.PATCHED_INPUT, 1)
    with pytest.raises(RuntimeError):
        mod.patch_text(partial)


def test_tracked_workflow_has_runtime_fields() -> None:
    mod._check_workflow()


def test_init_hook_is_added_once() -> None:
    original = "from . import audio, generate, loaders  # noqa: F401\n"
    patched = mod.patch_init_text(original)
    assert mod.PROMPT_HOOK_MARKER in patched
    assert "mlx_decode_tiling" in patched
    assert mod.patch_init_text(patched) == patched
    assert mod.is_init_patched(patched)


def test_init_hook_keeps_existing_vae_hook() -> None:
    existing = (
        "from . import audio, generate, loaders  # noqa: F401\n"
        "# Mary Studio: mlx_decode_tiling hook\n"
        "from pipeline.comfyui.mlx_decode_tiling import install as _mary_install\n"
    )
    patched = mod.patch_init_text(existing)
    assert patched.count("from pipeline.comfyui.mlx_decode_tiling import install as _mary_install") == 1
    assert mod.PROMPT_HOOK_MARKER in patched


def test_release_route_clears_prompt_cache() -> None:
    text = mod.PATCHED_INPUT + mod.PATCHED_SIGNATURE + mod.PATCHED_CALL + "\n\ndef _mary_release():\n" + mod.RELEASE_OLD + "\n"
    assert not mod.is_patched(text)
    patched = mod.patch_text(text)
    assert "_mary_clear_prompt_cache()" in patched
    assert "def _mary_clear_prompt_cache" in patched
    assert mod.is_patched(patched)
