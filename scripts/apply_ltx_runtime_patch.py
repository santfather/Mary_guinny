#!/usr/bin/env python3
"""Reproducibly install the minimal LTX node patch used by Mary Studio.

The custom node is a dependency, not a Mary source tree. This script applies
only three additive fields to its generate node, refuses unknown upstream
revisions, is idempotent, and can be rolled back.

Usage:
  python scripts/apply_ltx_runtime_patch.py --dry-run
  python scripts/apply_ltx_runtime_patch.py
  python scripts/apply_ltx_runtime_patch.py --check
  python scripts/apply_ltx_runtime_patch.py --rollback
"""

from __future__ import annotations

import argparse
import difflib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = Path("runtime/ComfyUI/custom_nodes/comfyui-ltx2-mlx")
EXPECTED_COMMIT = "d38b63abfffc32520cb31dd8b8471ba7bba52991"
BACKUP = NODE / "nodes/generate.py.bak-wp-ltx-mem-02"
NODE_INIT = NODE / "nodes/__init__.py"
INIT_BACKUP = NODE / "nodes/__init__.py.bak-wp-ltx-prompt-cache-01"
WORKFLOW = Path("comfyui-workflows/ltx23_mlx_q4_i2v.api.json")

ORIGINAL_INPUT = '''                io.String.Input("filename_prefix", default="ltx2mlx/video"),
            ],
'''
PATCHED_INPUT = '''                io.String.Input("filename_prefix", default="ltx2mlx/video"),
                io.Int.Input("stage1_steps", default=8, min=1, max=100, step=1),
                io.Int.Input("stage2_steps", default=3, min=1, max=100, step=1),
                io.Boolean.Input("enable_teacache", default=False),
            ],
'''
ORIGINAL_SIGNATURE = '''        frame_rate: float,
        filename_prefix: str,
        image=None,
    ) -> io.NodeOutput:
'''
PATCHED_SIGNATURE = '''        frame_rate: float,
        filename_prefix: str,
        stage1_steps: int = 8,
        stage2_steps: int = 3,
        enable_teacache: bool = False,
        image=None,
    ) -> io.NodeOutput:
'''
ORIGINAL_CALL = '''                cfg_scale=cfg_scale,
                image=image_path,
            )
'''
PATCHED_CALL = '''                cfg_scale=cfg_scale,
                stage1_steps=stage1_steps,
                stage2_steps=stage2_steps,
                enable_teacache=enable_teacache,
                image=image_path,
            )
'''


def is_patched(text: str) -> bool:
    fields = all(marker in text for marker in (PATCHED_INPUT, PATCHED_SIGNATURE, PATCHED_CALL))
    if not fields:
        return False
    if "def _mary_release" in text:
        return RELEASE_MARKER in text
    return True


def patch_text(text: str) -> str:
    if is_patched(text):
        return text
    fields = all(marker in text for marker in (PATCHED_INPUT, PATCHED_SIGNATURE, PATCHED_CALL))
    if not fields:
        if any(marker in text for marker in (PATCHED_INPUT, PATCHED_SIGNATURE, PATCHED_CALL)):
            raise RuntimeError("node is partially patched; restore it from backup/upstream first")
        for old, new in (
            (ORIGINAL_INPUT, PATCHED_INPUT),
            (ORIGINAL_SIGNATURE, PATCHED_SIGNATURE),
            (ORIGINAL_CALL, PATCHED_CALL),
        ):
            if old not in text:
                raise RuntimeError("unknown upstream generate.py structure; refusing to patch")
            text = text.replace(old, new, 1)
    if "def _mary_release" in text and RELEASE_MARKER not in text:
        if RELEASE_OLD not in text:
            raise RuntimeError("unknown upstream _mary_release structure; refusing to patch")
        text = text.replace("def _mary_release():", CLEAR_PROMPT_CACHE + "def _mary_release():", 1)
        text = text.replace(RELEASE_OLD, RELEASE_NEW, 1)
    return text


def apply_path(target: Path, backup: Path, *, dry_run: bool = False) -> str:
    """Apply to one file; returns 'patched' or 'already-patched'."""
    original = target.read_text()
    if is_patched(original):
        return "already-patched"
    patched = patch_text(original)
    if dry_run:
        return "dry-run"
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        shutil.copyfile(target, backup)
    tmp = target.with_suffix(".py.tmp")
    tmp.write_text(patched)
    os.replace(tmp, target)
    return "patched"


def rollback_path(target: Path, backup: Path) -> None:
    if not backup.is_file():
        raise FileNotFoundError(backup)
    shutil.copyfile(backup, target)


def _upstream_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT / NODE), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return result.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


VAE_HOOK_MARKER = "mlx_decode_tiling"
RELEASE_MARKER = "_mary_clear_prompt_cache"
CLEAR_PROMPT_CACHE = """def _mary_clear_prompt_cache() -> None:
    try:
        from pipeline.comfyui.mlx_prompt_cache import CACHE as _mary_prompt_cache

        _mary_prompt_cache.clear()
    except Exception:  # noqa: BLE001 — release не должен падать из-за кэша
        pass


"""
RELEASE_OLD = """    dropped = len(_PIPELINE_CACHE)
    _PIPELINE_CACHE.clear()
    _mary_gc.collect()"""
RELEASE_NEW = """    dropped = len(_PIPELINE_CACHE)
    _PIPELINE_CACHE.clear()
    _mary_clear_prompt_cache()
    _mary_gc.collect()"""
PROMPT_HOOK_MARKER = "MARY_PROMPT_CACHE_HOOK"
GEMMA_STREAM_HOOK_MARKER = "MARY_GEMMA_STREAM_HOOK"
PROMPT_HOOK = """# MARY_PROMPT_CACHE_HOOK: кэш эмбеддингов промпта для LTX-2.3 (Gemma 3).
try:
    import sys as _mary_pc_sys
    from pathlib import Path as _mary_pc_path

    _mary_pc_repo = _mary_pc_path(__file__).resolve().parents[5]
    if (_mary_pc_repo / "pipeline" / "comfyui" / "mlx_prompt_cache.py").is_file():
        _mary_pc_sys.path.insert(0, str(_mary_pc_repo))
        from pipeline.comfyui.mlx_prompt_cache import install as _mary_pc_install

        print(f"[mary prompt-cache] {_mary_pc_install()}", file=_mary_pc_sys.stderr)
except Exception as _mary_pc_error:  # noqa: BLE001 — узел должен грузиться и без патча
    print(f"[mary prompt-cache] патч не установлен: {_mary_pc_error}", file=__import__("sys").stderr)
"""
GEMMA_STREAM_HOOK = """# MARY_GEMMA_STREAM_HOOK: послойное кодирование Gemma 3 для LTX-2.3.
try:
    import sys as _mary_gs_sys
    from pathlib import Path as _mary_gs_path

    _mary_gs_repo = _mary_gs_path(__file__).resolve().parents[5]
    if (_mary_gs_repo / "pipeline" / "comfyui" / "mlx_gemma_stream.py").is_file():
        _mary_gs_sys.path.insert(0, str(_mary_gs_repo))
        from pipeline.comfyui.mlx_gemma_stream import install as _mary_gs_install

        print(f"[mary gemma-stream] {_mary_gs_install()}", file=_mary_gs_sys.stderr)
except Exception as _mary_gs_error:  # noqa: BLE001 — узел должен грузиться и без патча
    print(f"[mary gemma-stream] патч не установлен: {_mary_gs_error}", file=__import__("sys").stderr)
"""
VAE_HOOK = """# Mary Studio: декодирование VAE без пространственного «креста» (pipeline/comfyui/mlx_decode_tiling.py).
try:
    import sys as _sys
    from pathlib import Path as _Path

    _repo = _Path(__file__).resolve().parents[5]
    if (_repo / "pipeline" / "comfyui" / "mlx_decode_tiling.py").is_file():
        _sys.path.insert(0, str(_repo))
        from pipeline.comfyui.mlx_decode_tiling import install as _mary_install

        print(f"[mary vae-decode] temporal-only tiling: {_mary_install()}", file=_sys.stderr)
except Exception as _error:  # noqa: BLE001 — узел должен грузиться и без патча
    print(f"[mary vae-decode] патч не установлен: {_error}", file=__import__('sys').stderr)
"""


def is_init_patched(text: str) -> bool:
    return PROMPT_HOOK_MARKER in text and GEMMA_STREAM_HOOK_MARKER in text


def patch_init_text(text: str) -> str:
    if is_init_patched(text):
        return text
    result = text.rstrip() + "\n\n"
    if VAE_HOOK_MARKER not in text:
        result += VAE_HOOK + "\n"
    if PROMPT_HOOK_MARKER not in text:
        result += PROMPT_HOOK + "\n"
    if GEMMA_STREAM_HOOK_MARKER not in text:
        result += GEMMA_STREAM_HOOK
    return result


def _check_workflow() -> None:
    import json

    path = ROOT / WORKFLOW
    data = json.loads(path.read_text())
    gen = next((n for n in data.values() if n.get("class_type") == "LTX2MLXGenerate"), None)
    if gen is None or not {"stage1_steps", "stage2_steps", "enable_teacache"} <= set(gen["inputs"]):
        raise RuntimeError("workflow does not carry the stage/teacache fields")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--rollback", action="store_true")
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    target = ROOT / NODE / "nodes/generate.py"
    init_target = ROOT / NODE_INIT
    if not target.is_file() or not init_target.is_file():
        print(f"ERROR: custom node not found: {target} / {init_target}", file=sys.stderr)
        return 2
    if args.rollback:
        restored = []
        for path, backup in ((target, BACKUP), (init_target, INIT_BACKUP)):
            if backup.is_file():
                rollback_path(path, backup)
                restored.append(str(path))
        if not restored:
            print("ERROR: backups not found", file=sys.stderr)
            return 2
        print("restored: " + ", ".join(restored))
        return 0
    commit = _upstream_commit()
    if commit != EXPECTED_COMMIT and not args.force:
        print(f"ERROR: upstream commit {commit!r} != expected {EXPECTED_COMMIT}", file=sys.stderr)
        return 2
    _check_workflow()
    original = target.read_text()
    init_original = init_target.read_text()
    patched = patch_text(original)
    init_patched = patch_init_text(init_original)
    if args.check or args.dry_run:
        for before, after, fromfile, tofile in (
            (original, patched, "generate.py (upstream)", "generate.py (patched)"),
            (init_original, init_patched, "__init__.py (upstream)", "__init__.py (patched)"),
        ):
            if before != after:
                print("".join(difflib.unified_diff(
                    before.splitlines(keepends=True), after.splitlines(keepends=True),
                    fromfile=fromfile, tofile=tofile)))
            else:
                print(f"already patched: {tofile}")
        return 0
    result = apply_path(target, BACKUP)
    if is_init_patched(init_original):
        init_result = "already-patched"
    else:
        if not INIT_BACKUP.exists():
            shutil.copyfile(init_target, INIT_BACKUP)
        tmp = init_target.with_suffix(".py.tmp")
        tmp.write_text(init_patched)
        os.replace(tmp, init_target)
        init_result = "patched"
    print(f"{result}: {target}; backup={BACKUP}")
    print(f"{init_result}: {init_target}; backup={INIT_BACKUP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
