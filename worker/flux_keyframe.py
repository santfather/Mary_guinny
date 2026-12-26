"""Кадр по нескольким референсам: FLUX через mflux (DECISIONS §4.35, §4.38).

§4.38: по умолчанию FLUX 3 Image Klein (сохранённая 4-битная сборка в
`runtime/models/flux3-klein-q4`, 16 шагов): лучше слушается поз и поворотов.
Если её нет — FLUX.2 klein, как раньше. Job с `keyframe_role=end` получает
стартовый кадр шота первым изображением («image 1») — так собирается конечный кадр.

mflux живёт в отдельном окружении (`flux/`, venv в `runtime/flux/.venv`) и
запускается подпроцессом: веса FLUX (~4,2 ГБ на пике) освобождаются сразу после
кадра и не лежат в памяти рядом с LTX. Очерёдность с LTX обеспечивает сервер
(одна GPU-job за раз, `GPU_JOB_KINDS`) и единственный процесс воркера.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from client import ClaimedJob, WorkerClient, WorkerError

REPO_ROOT = Path(__file__).resolve().parents[1]
MFLUX_BIN_DIR = REPO_ROOT / "runtime" / "flux" / ".venv" / "bin"
DEFAULT_MFLUX_BIN = MFLUX_BIN_DIR / "mflux-generate-flux2-edit"
# Готовая 4-битная сборка (≈4,3 ГБ); база — FLUX.2 klein 4B (Apache-2.0).
DEFAULT_FLUX_MODEL = "Runpod/FLUX.2-klein-4B-mflux-4bit"
DEFAULT_FLUX_BASE_MODEL = "flux2-klein-4b"
# FLUX 3 Image Klein (FLUX Kommunity License): `mflux-save --quantize 4` из открытого
# зеркала ml-resources/flux-3-image-klein, ≈5 ГБ на диске, пик ≈12 ГБ, ≈170 с на кадр.
FLUX3_MODEL_DIR = REPO_ROOT / "runtime" / "models" / "flux3-klein-q4"
FLUX3_BASE_MODEL = "flux3-image-klein"
WORKFLOW_VERSION = "flux2-klein-ref-v1"
FLUX3_WORKFLOW_VERSION = "flux3-klein-ref-v1"


def is_flux3(base_model: str) -> bool:
    return base_model.strip().lower().startswith("flux3")


def default_model() -> tuple[str, str]:
    """Модель и база mflux по умолчанию: env, иначе FLUX 3 (если скачан), иначе FLUX.2."""

    model = os.environ.get("MARY_FLUX_MODEL")
    if model:
        return model, os.environ.get("MARY_FLUX_BASE_MODEL", DEFAULT_FLUX_BASE_MODEL)
    if (FLUX3_MODEL_DIR / "mflux_model.json").is_file():
        return str(FLUX3_MODEL_DIR), FLUX3_BASE_MODEL
    return DEFAULT_FLUX_MODEL, DEFAULT_FLUX_BASE_MODEL


def default_steps(base_model: str) -> int:
    """FLUX 3 Klein дистиллирован на 16 шагов, FLUX.2 klein — на 4."""

    return 16 if is_flux3(base_model) else 4
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class FluxSettings:
    mflux_bin: Path
    model: str = DEFAULT_FLUX_MODEL
    base_model: str = DEFAULT_FLUX_BASE_MODEL
    steps: int | None = None
    timeout_s: float = 1200.0
    heartbeat_s: float = 10.0
    lease_seconds: int = 300

    @property
    def default_steps(self) -> int:
        return self.steps if self.steps is not None else default_steps(self.base_model)

    @property
    def workflow_version(self) -> str:
        return FLUX3_WORKFLOW_VERSION if is_flux3(self.base_model) else WORKFLOW_VERSION


def resolve_mflux_bin(value: str | None, base_model: str = DEFAULT_FLUX_BASE_MODEL) -> Path | None:
    """Путь к mflux из аргумента/окружения либо из `runtime/flux`; None — FLUX выключен."""

    raw = value or os.environ.get("MARY_MFLUX_BIN")
    if raw:
        path = Path(raw).expanduser()
    else:
        path = MFLUX_BIN_DIR / (
            "mflux-generate-flux3-edit" if is_flux3(base_model) else "mflux-generate-flux2-edit"
        )
    return path if path.is_file() and os.access(path, os.X_OK) else None


class FluxError(RuntimeError):
    def __init__(self, error_code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retryable = retryable


def build_command(
    settings: FluxSettings,
    *,
    images: list[Path],
    prompt: str,
    width: int,
    height: int,
    steps: int,
    seed: int,
    output: Path,
) -> list[str]:
    return [
        str(settings.mflux_bin),
        "--model",
        settings.model,
        "--base-model",
        settings.base_model,
        "--image-paths",
        *[str(path) for path in images],
        "--prompt",
        prompt,
        "--width",
        str(width),
        "--height",
        str(height),
        "--steps",
        str(steps),
        "--seed",
        str(seed),
        "--no-exif",
        "--output",
        str(output),
    ]


def _int_input(inputs: dict[str, object], key: str, default: int) -> int:
    value = inputs.get(key)
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return default


def _heartbeat(
    api: WorkerClient, job: ClaimedJob, worker_name: str, settings: FluxSettings,
    progress: float, stage: str,
) -> dict[str, object]:
    result = api.heartbeat(
        job.job_id,
        worker_name,
        progress=progress,
        stage=stage,
        lease_seconds=settings.lease_seconds,
    )
    return result if isinstance(result, dict) else {}


def _run(
    command: list[str],
    *,
    settings: FluxSettings,
    on_tick: Callable[[float], None],
    popen: Callable[..., subprocess.Popen] = subprocess.Popen,
    log_path: Path,
) -> None:
    """Запускает mflux и шлёт heartbeat, пока он работает; отмена убивает процесс."""

    started = time.monotonic()
    with log_path.open("wb") as log:
        process = popen(command, stdout=log, stderr=subprocess.STDOUT)
        try:
            while True:
                try:
                    code = process.wait(timeout=settings.heartbeat_s)
                    break
                except subprocess.TimeoutExpired:
                    elapsed = time.monotonic() - started
                    if elapsed > settings.timeout_s:
                        raise FluxError(
                            "flux_timeout", f"mflux дольше {settings.timeout_s:.0f} с",
                            retryable=True,
                        )
                    on_tick(elapsed)
        except BaseException:
            process.kill()
            process.wait()
            raise
    if code != 0:
        tail = log_path.read_bytes()[-1500:].decode("utf-8", "replace")
        raise FluxError("flux_failed", f"mflux завершился с кодом {code}: {tail}", retryable=True)


def render_ref_keyframe(
    api: WorkerClient,
    job: ClaimedJob,
    worker_name: str,
    settings: FluxSettings,
    *,
    popen: Callable[..., subprocess.Popen] = subprocess.Popen,
) -> dict[str, object]:
    """Обрабатывает `ref_keyframe` job; возвращает ответ complete/fail."""

    try:
        return _render(api, job, worker_name, settings, popen)
    except FluxError as error:
        return api.fail(
            job.job_id,
            worker_name,
            error.error_code,
            retryable=error.retryable,
            message=str(error),
        )


def _render(
    api: WorkerClient,
    job: ClaimedJob,
    worker_name: str,
    settings: FluxSettings,
    popen: Callable[..., subprocess.Popen],
) -> dict[str, object]:
    inputs = job.inputs
    prompt = str(inputs.get("prompt") or "").strip()
    if not prompt:
        raise FluxError("missing_prompt", "у job нет описания кадра")
    references = inputs.get("references")
    if not isinstance(references, list):
        references = []
    end_role = inputs.get("keyframe_role") == "end"
    start = inputs.get("start_image") if end_role else None
    if end_role and (not isinstance(start, dict) or not start.get("content_url")):
        raise FluxError("missing_start_frame", "конечному кадру нужен стартовый кадр шота")
    if not references and not end_role:
        raise FluxError("missing_references", "у job нет референсов")
    width = _int_input(inputs, "image_width", 960)
    height = _int_input(inputs, "image_height", 576)
    steps = _int_input(inputs, "steps", settings.default_steps)
    seed_value = inputs.get("seed")
    seed = seed_value if isinstance(seed_value, int) and not isinstance(seed_value, bool) else 0

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="flux-keyframe-") as directory:
        workdir = Path(directory)
        images: list[Path] = []
        sources = ([start] if end_role else []) + list(references)
        for index, item in enumerate(sources, start=1):
            if not isinstance(item, dict) or not item.get("content_url"):
                raise FluxError("invalid_reference", f"референс {index} без content_url")
            target = workdir / f"ref_{index}.png"
            try:
                actual = api.download(str(item["content_url"]), target)
            except WorkerError as error:
                raise FluxError("reference_download_failed", str(error), retryable=True) from error
            if item.get("sha256") and actual != item["sha256"]:
                raise FluxError(
                    "reference_sha256_mismatch",
                    f"референс {index}: expected {item['sha256']}, actual {actual}",
                )
            images.append(target)
        _heartbeat(api, job, worker_name, settings, 0.05, "prepare")

        output = workdir / "keyframe.png"
        command = build_command(
            settings,
            images=images,
            prompt=prompt,
            width=width,
            height=height,
            steps=steps,
            seed=seed,
            output=output,
        )

        def on_tick(elapsed: float) -> None:
            reply = _heartbeat(
                api, job, worker_name, settings,
                min(0.9, 0.1 + elapsed / (60.0 * steps)), "flux",
            )
            if reply.get("status") == "cancel_requested":
                raise FluxError("cancelled_by_user", "cancel requested by user")

        _run(command, settings=settings, on_tick=on_tick, popen=popen,
             log_path=workdir / "mflux.log")

        if not output.is_file() or not output.read_bytes()[:8] == PNG_SIGNATURE:
            raise FluxError("invalid_output", "mflux не создал PNG", retryable=True)
        render_seconds = round(time.monotonic() - started, 3)

        _heartbeat(api, job, worker_name, settings, 0.95, "upload")
        artifact = api.upload_artifact(job.job_id, worker_name, "keyframe", output, "image/png")
        try:
            from render_metrics import record as record_metric  # noqa: PLC0415

            record_metric({
                "job_id": job.job_id, "attempt_id": job.attempt_id, "kind": "ref_keyframe",
                "model": settings.model, "base_model": settings.base_model,
                "width": width, "height": height, "steps": steps,
                "reference_count": len(images), "total_s": render_seconds, "success": True,
            })
        except (ImportError, OSError):
            pass
        result = api.complete(
            job.job_id,
            worker_name,
            workflow_version=settings.workflow_version,
            model_hash=settings.model,
            seed=seed,
            parameters={
                "model": settings.model,
                "base_model": settings.base_model,
                "image_width": width,
                "image_height": height,
                "steps": steps,
                "reference_count": len(images),
                "render_seconds": render_seconds,
                **({"keyframe_role": "end"} if end_role else {}),
            },
        )
    print(
        f"ref_keyframe {job.job_id}: {len(images)} refs, {width}x{height}, "
        f"{render_seconds:.1f} s",
        file=sys.stderr,
    )
    return result | {"artifact_id": artifact.get("id")}
