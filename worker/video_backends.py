"""Переключаемые видео-бэкенды для бенчмарка моделей (ветка бенчмарка, не production).

По умолчанию воркер рендерит LTX-2.3 через ComfyUI (`ltx23`). Переменная
`MARY_VIDEO_BACKEND` переключает i2v-рендер на CLI другой модели, установленной в
`runtime/bench/` (отдельные venv, чтобы не трогать окружение ComfyUI):

- `ltx25`  — LTX-2.5 через `ltx_pipelines_mlx generate --distilled` (dgrauet/ltx-2-mlx);
- `k6lite` — Kandinsky 6.0 Lite-distill 5s через `kandinsky6-mlx/scripts/generate.py`.

Дальше общий путь воркера: ffprobe → upload → complete, так что результат
появляется попыткой шота в проекте Mary Studio.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_ROOT = REPO_ROOT / "runtime" / "bench"
DEFAULT_BACKEND = "ltx23"


@dataclass(frozen=True)
class CliBackend:
    name: str
    model: str
    workflow_version: str
    quantization: str

    def build_command(
        self,
        *,
        image: Path,
        prompt: str,
        width: int,
        height: int,
        frames: int,
        fps: int,
        seed: int,
        output: Path,
    ) -> list[str]:
        raise NotImplementedError

    def render_size(self, width: int, height: int) -> tuple[int, int]:
        return width, height


@dataclass(frozen=True)
class Ltx25Backend(CliBackend):
    # LTX-2.5 q8 от MrMofer (открыто, с лицензией LTX-2 Community) читается его форком ltx-2-mlx
    # (ветка ltx25, коммит 5795228): раскладка text_encoder/ отличается от паков dgrauet.
    python: Path = Path(os.environ.get(
        "MARY_LTX25_PYTHON", BENCH_ROOT / "src" / "ltx-2-mlx-mrmofer" / ".venv" / "bin" / "python"
    ))
    low_ram: bool = True

    def build_command(self, *, image, prompt, width, height, frames, fps, seed, output):
        command = [
            str(self.python), "-m", "ltx_pipelines_mlx", "generate", "--distilled",
            "--model", self.model,
            "--image", str(image), "0", "1.0",
            "-W", str(width), "-H", str(height),
            "-f", str(frames), "--frame-rate", str(fps),
            "--seed", str(seed),
            "--prompt", prompt,
            "-o", str(output),
        ]
        if self.low_ram:
            command.append("--low-ram")
        return command


_QUOTED = re.compile(r"[\"«]([^\"»]+)[\"»]")


def kandinsky_prompt(prompt: str) -> str:
    """Kandinsky 6 описывает звук отдельно: `<AUDCAP>…<ENDAUDCAP>`.

    Реплику в кавычках из нашего motion-промпта переносим в аудио-подпись, чтобы
    модель озвучила её; без реплики — только тихий фон.
    """

    if "<AUDCAP>" in prompt:
        return prompt
    lines = _QUOTED.findall(prompt)
    if lines:
        speech = " ".join(f'"{line.strip()}"' for line in lines)
        audio = f"A man speaks clearly in Russian: {speech} Quiet seaside evening ambience, no music."
    else:
        audio = "Quiet natural ambience, no music, no speech."
    return f"{prompt} <AUDCAP>{audio}<ENDAUDCAP>"


@dataclass(frozen=True)
class Kandinsky6Backend(CliBackend):
    root: Path = BENCH_ROOT / "src" / "kandinsky6-mlx"
    weights: Path = BENCH_ROOT / "weights" / "k6-lite-distill"
    text_root: Path = BENCH_ROOT / "weights" / "k6-lite-distill-text"
    qwen_bits: int = 8  # Qwen2.5-VL 7B в bf16 (15,5 ГБ) на 18 ГБ не помещается рядом с системой
    cache_limit_gib: float = 2.0
    long_side: int = 864

    def render_size(self, width: int, height: int) -> tuple[int, int]:
        # Модель обучена на 864×480; держим ту же площадь и ориентацию шота, кратно 16.
        scale = self.long_side / max(width, height)
        return (max(16, round(width * scale / 16) * 16), max(16, round(height * scale / 16) * 16))

    def build_command(self, *, image, prompt, width, height, frames, fps, seed, output):
        return [
            str(self.root / ".venv" / "bin" / "python"),
            str(self.root / "scripts" / "generate.py"),
            "--weights", str(self.weights),
            "--text-root", str(self.text_root),
            "--qwen-bits", str(self.qwen_bits),
            "--image", str(image),
            "--width", str(width), "--height", str(height),
            "--num-frames", str(frames),
            "--seed", str(seed),
            "--cache-limit-gib", str(self.cache_limit_gib),
            "--vae-tiling", "on",
            "--prompt", kandinsky_prompt(prompt),
            "--out", str(output),
        ]


BACKENDS: dict[str, CliBackend] = {
    "ltx25": Ltx25Backend(
        name="ltx25",
        model=os.environ.get("MARY_LTX25_MODEL", str(BENCH_ROOT / "weights" / "ltx25-mrmofer-q8")),
        workflow_version="bench-ltx25-mlx-distilled-cli-v1",
        quantization="q8",
    ),
    "k6lite": Kandinsky6Backend(
        name="k6lite",
        model="kandinskylab/Kandinsky-6.0-Lite-distill-5s (VVladTech MLX)",
        workflow_version="bench-k6lite-distill-mlx-cli-v1",
        quantization="bf16",
    ),
}


def selected_backend(value: str | None = None) -> CliBackend | None:
    """`None` — штатный путь LTX-2.3/ComfyUI."""

    name = (value if value is not None else os.environ.get("MARY_VIDEO_BACKEND", "")).strip().lower()
    if not name or name == DEFAULT_BACKEND:
        return None
    try:
        return BACKENDS[name]
    except KeyError as error:
        raise ValueError(f"неизвестный MARY_VIDEO_BACKEND={name!r}; есть: {', '.join(BACKENDS)}") from error
