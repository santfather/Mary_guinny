"""Проверка на настоящем Blender: правка камеры в .blend доезжает до нового черновика.

Запуск: `cd backend && .venv/bin/python ../scripts/spikes/blender_blend_roundtrip.py`
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.blockout import BlockoutScene, find_blender, render  # noqa: E402

blender = find_blender(Path("/Applications/Blender.app/Contents/MacOS/Blender"))
assert blender, "Blender не установлен"
scene = BlockoutScene.model_validate({
    "width": 256, "height": 256, "room": {},
    "objects": [{"name": "man", "kind": "figure", "keys": [{"position": [0, 0, 0]}]}],
    "camera": {"keys": [{"position": [0, -4, 1.5], "look_at": [0, 0, 1]}]},
})
with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
    size = dict(width=256, height=256, frames=2, fps=24)
    first = render(blender, Path(one), scene=scene, **size)
    subprocess.run([
        str(blender), "--background", str(first.blend), "--python-exit-code", "1", "--python-expr",
        "import bpy; c=bpy.data.objects['camera']; c.animation_data_clear(); c.location.x=2;"
        "bpy.ops.wm.save_mainfile()",
    ], check=True, capture_output=True)
    second = render(blender, Path(two), blend=first.blend, **size)
    pair = [Image.open(item.first_frame).convert("L") for item in (first, second)]
    assert ImageChops.difference(*pair).getbbox(), "правка не видна в новом черновике"
    print("ok", second.info)
