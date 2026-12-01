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
    return all(marker in text for marker in (PATCHED_INPUT, PATCHED_SIGNATURE, PATCHED_CALL))


def patch_text(text: str) -> str:
    if is_patched(text):
        return text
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
    if not target.is_file():
        print(f"ERROR: custom node not found: {target}", file=sys.stderr)
        return 2
    if args.rollback:
        try:
            rollback_path(target, BACKUP)
        except FileNotFoundError:
            print(f"ERROR: backup not found: {BACKUP}", file=sys.stderr)
            return 2
        print(f"restored {target} from {BACKUP}")
        return 0
    commit = _upstream_commit()
    if commit != EXPECTED_COMMIT and not args.force:
        print(f"ERROR: upstream commit {commit!r} != expected {EXPECTED_COMMIT}", file=sys.stderr)
        return 2
    _check_workflow()
    original = target.read_text()
    if is_patched(original):
        print("already patched (idempotent)")
        return 0
    patched = patch_text(original)
    if args.check or args.dry_run:
        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                patched.splitlines(keepends=True),
                fromfile="generate.py (upstream)",
                tofile="generate.py (patched)",
            )
        )
        print(diff)
        return 0
    result = apply_path(target, BACKUP)
    print(f"{result}: {target}; backup={BACKUP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
