"""a2v: видео под звук проекта (DECISIONS §4.36).

Узел ComfyUI `LTX2MLXAudioToVideo` умеет только dev-конвейер с CFG (в разы дольше),
поэтому a2v-рендер идёт через CLI `ltx_pipelines_mlx a2v --distilled` из того же
окружения ComfyUI, подпроцессом — как кадр FLUX (§4.35). Веса освобождаются по
завершении процесса; одна GPU-job за раз обеспечивается сервером.

§4.39: если воркер рендерит на LTX-2.5, a2v тоже идёт на ней — через `mlx_direct_cli.py`
(патчи Mary, бюджет декодера) и с `--low-ram`. `MARY_A2V_BACKEND=ltx23|ltx25` выбирает
модель явно; без него она та же, что у обычных шотов.
"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import video_backends

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LTX_PYTHON = REPO_ROOT / "runtime" / "ComfyUI" / ".venv" / "bin" / "python"
DEFAULT_LTX_MODEL = "dgrauet/ltx-2.3-mlx-q4"
WORKFLOW_VERSION = "ltx23-mlx-q4-a2v-distilled-cli-v1"
WORKFLOW_VERSION_25 = "ltx25-mlx-q8-a2v-distilled-cli-v1"
DIRECT_CLI = Path(__file__).resolve().parent / "mlx_direct_cli.py"


class A2VError(RuntimeError):
    def __init__(self, error_code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retryable = retryable


@dataclass(frozen=True)
class A2VSettings:
    python: Path = DEFAULT_LTX_PYTHON
    model: str = DEFAULT_LTX_MODEL
    timeout_s: float = 3600.0
    heartbeat_s: float = 10.0
    backend: str = "ltx23"
    workflow_version: str = WORKFLOW_VERSION
    quantization: str = "int4-g64"
    direct: bool = False  # через mlx_direct_cli.py с патчами Mary и --low-ram


def resolve_ltx_python(value: str | None = None) -> Path:
    raw = value or os.environ.get("MARY_LTX_PYTHON")
    return Path(raw).expanduser() if raw else DEFAULT_LTX_PYTHON


def select_settings(*, timeout_s: float) -> A2VSettings:
    """Модель a2v: `MARY_A2V_BACKEND`, иначе LTX-2.5, если на ней идут обычные шоты."""

    name = (os.environ.get("MARY_A2V_BACKEND") or "").strip().lower()
    if name not in ("", "ltx23", "ltx25"):
        raise ValueError(f"MARY_A2V_BACKEND={name!r}; ожидается ltx23 или ltx25")
    if not name:
        selected = video_backends.selected_backend()
        name = "ltx25" if selected is not None and selected.name == "ltx25" else "ltx23"
    python = resolve_ltx_python()
    if name == "ltx23":
        return A2VSettings(python=python, timeout_s=timeout_s)
    return A2VSettings(
        python=python,
        model=video_backends.ltx25_model(),
        timeout_s=timeout_s,
        backend="ltx25",
        workflow_version=WORKFLOW_VERSION_25,
        quantization=video_backends.BACKENDS["ltx25"].quantization,
        direct=True,
    )


def build_command(
    settings: A2VSettings,
    *,
    audio: Path,
    audio_start_s: float,
    image: Path,
    prompt: str,
    width: int,
    height: int,
    frames: int,
    fps: int,
    seed: int,
    stage1_steps: int,
    stage2_steps: int,
    output: Path,
) -> list[str]:
    entry = [str(DIRECT_CLI)] if settings.direct else ["-m", "ltx_pipelines_mlx"]
    return [
        str(settings.python),
        *entry,
        "a2v",
        "--distilled",
        "--model",
        settings.model,
        "--audio",
        str(audio),
        "--audio-start",
        f"{audio_start_s:.3f}",
        "--image",
        str(image),
        "--width",
        str(width),
        "--height",
        str(height),
        "--frames",
        str(frames),
        "--frame-rate",
        str(fps),
        "--seed",
        str(seed),
        "--stage1-steps",
        str(stage1_steps),
        "--stage2-steps",
        str(stage2_steps),
        "--prompt",
        prompt,
        "-o",
        str(output),
        *(["--low-ram"] if settings.direct else []),
    ]


def run(
    command: list[str],
    *,
    settings: A2VSettings,
    on_tick: Callable[[float], None],
    log_path: Path,
    popen: Callable[..., subprocess.Popen] = subprocess.Popen,
) -> None:
    """Запускает CLI и шлёт heartbeat; исключение из `on_tick` (отмена) убивает процесс."""

    started = time.monotonic()
    with log_path.open("wb") as log:
        process = popen(command, stdout=log, stderr=subprocess.STDOUT, env=os.environ.copy())
        try:
            while True:
                try:
                    code = process.wait(timeout=settings.heartbeat_s)
                    break
                except subprocess.TimeoutExpired:
                    elapsed = time.monotonic() - started
                    if elapsed > settings.timeout_s:
                        raise A2VError(
                            "a2v_timeout", f"a2v дольше {settings.timeout_s:.0f} с",
                            retryable=True,
                        )
                    on_tick(elapsed)
        except BaseException:
            process.kill()
            process.wait()
            raise
    if code != 0:
        tail = log_path.read_bytes()[-1500:].decode("utf-8", "replace")
        raise A2VError("a2v_failed", f"a2v завершился с кодом {code}: {tail}", retryable=True)
