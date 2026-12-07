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
