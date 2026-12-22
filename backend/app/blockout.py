"""Черновик шота в Blender: схема сцены и запуск Blender без интерфейса.

Blender рендерит серую сцену и карту глубины с одинаковой камерой. Серый клип
смотрит человек, его первый кадр идёт референсом в FLUX, а глубина ведёт
движение в LTX-2.3 через IC-LoRA Union Control.

Клиент присылает только JSON по схеме ниже; код и пути от него не принимаются.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCENE_SCRIPT = Path(__file__).resolve().parents[2] / "pipeline" / "blender" / "blockout_scene.py"
WORKFLOW_VERSION = "blender-blockout-v1"
MAX_FRAMES = 241
# Union Control проверен на 18 ГБ именно при этой площади кадра.
MAX_PIXELS = 832 * 448

Metres = Annotated[float, Field(ge=-50, le=50, allow_inf_nan=False)]
Point = tuple[Metres, Metres, Metres]
Size = Annotated[float, Field(gt=0, le=50, allow_inf_nan=False)]
Moment = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class BlockoutError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Joint = Literal[
    "spine", "head", "head_turn", "arm_l", "arm_r", "arm_l_out", "arm_r_out", "elbow_l", "elbow_r",
    "leg_l", "leg_r", "knee_l", "knee_r", "drop",
]
JointName = Literal["hand_l", "hand_r", "foot_l", "foot_r", "head", "body"]


class ObjectKey(_Strict):
    """Где объект стоит в момент `t` (0 — начало шота, 1 — конец)."""

    t: Moment = 0.0
    position: Point
    turn: float = Field(default=0.0, ge=-720, le=720, allow_inf_nan=False)
    # Наклон вперёд/назад вокруг основания объекта, градусы (падение, взлетевший черенок).
    tilt: float = Field(default=0.0, ge=-180, le=180, allow_inf_nan=False)
    # Суставы манекена в градусах поверх позы (`drop` — насколько опущен таз, метры):
    # руки и ноги вперёд, локти и колени сгибаются, spine/head — наклон вперёд.
    limbs: dict[Joint, Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]] | None = None


class Attach(_Strict):
    """С момента `from_t` предмет основанием в части тела манекена `to` и едет вместе с ней."""

    to: str = Field(min_length=1, max_length=40)
    joint: JointName = "hand_r"
    from_t: Moment = 0.0


class BlockoutObject(_Strict):
    name: str = Field(min_length=1, max_length=40)
    kind: Literal["figure", "box", "cylinder", "sphere"]
    shade: float = Field(default=0.6, ge=0.05, le=1)
    # Цвет для наглядности серого прохода (глубину не меняет).
    color: tuple[Moment, Moment, Moment] | None = None
    height: float = Field(default=1.75, ge=0.3, le=5)
    pose: Literal["stand", "sit", "reach", "arms_up", "zombie"] = "stand"
    build: Literal["average", "stocky", "slim", "female"] = "average"
    # walk/shuffle: ноги шагают сами, пока фигура перемещается между ключами.
    gait: Literal["none", "walk", "shuffle"] = "none"
    size: tuple[Size, Size, Size] = (1.0, 1.0, 1.0)
    attach: Attach | None = None
    keys: list[ObjectKey] = Field(min_length=1, max_length=32)


class CameraKey(_Strict):
    t: Moment = 0.0
    position: Point
    look_at: Point
    lens: float = Field(default=35.0, ge=12, le=200)


class BlockoutCamera(_Strict):
    keys: list[CameraKey] = Field(min_length=1, max_length=12)


class BlockoutRoom(_Strict):
    width: Size = 6.0
    depth: Size = 6.0
    height: Size = 2.9


class BlockoutLight(_Strict):
    position: Point = (-2.5, -2.0, 2.7)
    power: float = Field(default=250.0, ge=0, le=5000)
    ambient: float = Field(default=0.5, ge=0, le=5)


class BlockoutScene(_Strict):
    width: int = Field(default=832, ge=256, le=832)
    height: int = Field(default=448, ge=256, le=832)
    room: BlockoutRoom | None = None
    objects: list[BlockoutObject] = Field(min_length=1, max_length=40)
    camera: BlockoutCamera
    light: BlockoutLight = Field(default_factory=BlockoutLight)

    @model_validator(mode="after")
    def _attachments(self) -> BlockoutScene:
        figures = {item.name for item in self.objects if item.kind == "figure"}
        for item in self.objects:
            if item.attach is not None and (item.kind == "figure" or item.attach.to not in figures):
                raise ValueError(f"{item.name}: attach.to должен назвать манекен сцены")
        if len({item.name for item in self.objects}) != len(self.objects):
            raise ValueError("имена объектов должны быть уникальны")
        return self

    @model_validator(mode="after")
    def _frame_size(self) -> BlockoutScene:
        if self.width % 64 or self.height % 64:
            raise ValueError("width и height должны делиться на 64")
        if self.width * self.height > MAX_PIXELS:
            raise ValueError(f"кадр больше {MAX_PIXELS} пикселей")
        return self


@dataclass(frozen=True)
class BlockoutResult:
    gray: Path
    depth: Path
    first_frame: Path
    blend: Path
    info: dict[str, Any]


def find_blender(configured: Path) -> Path | None:
    if configured.is_file() and os.access(configured, os.X_OK):
        return configured
    found = shutil.which("blender")
    return Path(found) if found else None


_render_lock = threading.Lock()


@contextmanager
def exclusive() -> Iterator[None]:
    """Один Blender за раз: память общая с видео-моделью."""
    if not _render_lock.acquire(blocking=False):
        raise BlockoutError("blockout_busy", "другой черновик ещё рендерится")
    try:
        yield
    finally:
        _render_lock.release()


def _run(command: list[str], timeout_s: float, code: str) -> None:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired as error:
        raise BlockoutError("blockout_timeout", f"не уложились в {timeout_s:.0f} с") from error
    except OSError as error:
        raise BlockoutError(code, str(error)) from error
    if done.returncode != 0:
        raise BlockoutError(code, (done.stderr or done.stdout)[-800:])


def render(
    blender: Path,
    workdir: Path,
    *,
    width: int,
    height: int,
    frames: int,
    fps: int,
    scene: BlockoutScene | None = None,
    blend: Path | None = None,
    timeout_s: float = 600.0,
) -> BlockoutResult:
    """Рендерит JSON-сцену или поправленный человеком .blend в `workdir`."""

    if (scene is None) == (blend is None):
        raise ValueError("нужен ровно один источник: scene или blend")
    out = workdir / "frames"
    command = [
        str(blender), "--background", "--factory-startup", "--disable-autoexec",
        "--python-exit-code", "1", "--python", str(SCENE_SCRIPT), "--", "--out", str(out),
    ]
    if scene is not None:
        source = workdir / "scene.json"
        source.write_text(
            json.dumps({**scene.model_dump(mode="json"), "frames": frames, "fps": fps}), "utf-8"
        )
        command += ["--scene", str(source)]
        saved = out / "scene.blend"
    else:
        command += [
            "--blend", str(blend), "--width", str(width), "--height", str(height),
            "--frames", str(frames), "--fps", str(fps),
        ]
        saved = blend
    _run(command, timeout_s, "blender_failed")

    videos = {}
    for name in ("gray", "depth"):
        if len(list(out.glob(f"{name}_*.png"))) != frames:
            raise BlockoutError("blender_failed", f"Blender отдал не все кадры прохода {name}")
        videos[name] = workdir / f"{name}.mp4"
        _run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-framerate", str(fps), "-i", str(out / f"{name}_%04d.png"),
                "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(videos[name]),
            ],
            timeout_s,
            "blockout_encode_failed",
        )
    return BlockoutResult(
        gray=videos["gray"],
        depth=videos["depth"],
        first_frame=out / "gray_0001.png",
        blend=saved,
        info=json.loads((out / "info.json").read_text("utf-8")),
    )


def open_window(blender: Path, target: Path) -> None:
    """Обычное окно Blender, живёт независимо от backend."""
    subprocess.Popen(
        [str(blender), "--disable-autoexec", str(target)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


@contextmanager
def workspace() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="mary-blockout-") as directory:
        yield Path(directory)
