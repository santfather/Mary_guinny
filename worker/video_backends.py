"""Переключаемые видео-бэкенды: LTX-2.5/2.3 через прямой MLX CLI или LTX-2.3 через ComfyUI.

С 2026-12-25 (Vlad: «давай заменим версию 2.3 на 2.5») по умолчанию воркер рендерит LTX-2.5
через `mlx_direct_cli.py`, если веса 2.5 лежат на месте; иначе — LTX-2.3 через ComfyUI, как раньше.
`MARY_VIDEO_BACKEND` выбирает явно (`ltx23` — ComfyUI, `ltx23mlx`, `ltx25`, `k6lite`):

- `ltx25`  — LTX-2.5 тем же `ltx_pipelines_mlx` 0.18 (пак mlx-community: int8 DiT + компоненты,
  `runtime/bench/weights/ltx25-q8`, `MARY_LTX25_MODEL`);
- `k6lite` — Kandinsky 6.0 Lite-distill 5s через `kandinsky6-mlx/scripts/generate.py`.

Дальше общий путь воркера: ffprobe → upload → complete, так что результат
появляется попыткой шота в проекте Mary Studio.
"""

from __future__ import annotations

import os
import shlex
import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_ROOT = REPO_ROOT / "runtime" / "bench"
DEFAULT_BACKEND = "ltx23"  # LTX-2.3 через ComfyUI: `selected_backend()` отдаёт для него None
LTX23_MODEL = "dgrauet/ltx-2.3-mlx-q4"
LTX25_MODEL_DIR = BENCH_ROOT / "weights" / "ltx25-q8"


def ltx25_model() -> str:
    return os.environ.get("MARY_LTX25_MODEL", str(LTX25_MODEL_DIR))


def _ltx25_files_present() -> bool:
    return (Path(ltx25_model()) / "transformer-distilled.safetensors").is_file()


def ltx25_available() -> bool:
    return _ltx25_files_present()


def default_backend_name() -> str:
    """Бэкенд без `MARY_VIDEO_BACKEND`: LTX-2.5, если его веса на месте, иначе LTX-2.3/ComfyUI."""

    return "ltx25" if ltx25_available() else DEFAULT_BACKEND


@dataclass(frozen=True)
class Anchor:
    """Дополнительный якорь LTX (§4.38): кадр `frame` видео тянется к картинке `path`."""

    path: Path
    frame: int
    strength: float


def anchor_args(anchors: tuple[Anchor, ...] | list[Anchor]) -> list[str]:
    args: list[str] = []
    for anchor in anchors:
        args += ["--image", str(anchor.path), str(int(anchor.frame)), f"{float(anchor.strength):g}"]
    return args


@dataclass(frozen=True)
class CliBackend:
    name: str
    model: str
    workflow_version: str
    quantization: str
    supports_anchors = False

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
        anchors: tuple[Anchor, ...] = (),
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
    supports_anchors = True

    def build_command(self, *, image, prompt, width, height, frames, fps, seed, output, anchors=()):
        command = [
            str(self.python), "-m", "ltx_pipelines_mlx", "generate", "--distilled",
            "--model", self.model,
            "--image", str(image), "0", "1.0",
            *anchor_args(anchors),
            "-W", str(width), "-H", str(height),
            "-f", str(frames), "--frame-rate", str(fps),
            "--seed", str(seed),
            "--prompt", prompt,
            "-o", str(output),
        ]
        if self.low_ram:
            command.append("--low-ram")
        return command


LTX23_MLX_MODES = ("distilled", "one-stage", "two-stage", "two-stages-hq")


def _env_flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Ltx23MlxBackend(CliBackend):
    """LTX-2.3 напрямую через `ltx_pipelines_mlx`, без ComfyUI (те же веса и та же библиотека).

    Нода ComfyUI зовёт тот же `generate_and_save`, поэтому при одинаковых параметрах
    картинка должна совпасть; выигрыш — доступ к параметрам, которых нода не даёт:
    режим пайплайна (one-stage / two-stage dev+CFG / HQ), CRF стартового кадра,
    энхансер промпта Gemma, q8-веса, NAG-негатив. Всё настраивается env-ами
    `MARY_MLX_*` (см. README воркера), значения по умолчанию = штатный профиль bf16.
    """

    python: Path = Path(os.environ.get(
        "MARY_MLX_PYTHON", REPO_ROOT / "runtime" / "ComfyUI" / ".venv" / "bin" / "python"
    ))
    supports_anchors = True

    @staticmethod
    def mode() -> str:
        mode = (os.environ.get("MARY_MLX_MODE") or "distilled").strip().lower()
        if mode not in LTX23_MLX_MODES:
            raise ValueError(f"MARY_MLX_MODE={mode!r}; ожидается одно из {LTX23_MLX_MODES}")
        return mode

    def build_command(self, *, image, prompt, width, height, frames, fps, seed, output, anchors=()):
        mode = self.mode()
        image_arg = [str(image), "0", "1.0"]
        crf = (os.environ.get("MARY_MLX_CRF") or "").strip()
        if crf:
            image_arg += ["auto", str(int(crf))]
        command = [
            str(self.python), str(Path(__file__).resolve().parent / "mlx_direct_cli.py"), "generate", f"--{mode}",
            "--model", self.model,
            "--image", *image_arg,
            *anchor_args(anchors),
            "-W", str(width), "-H", str(height),
            "-f", str(frames), "--frame-rate", str(fps),
            "--seed", str(seed),
            "--prompt", prompt,
            "-o", str(output),
            "--low-ram",
        ]
        steps1 = (os.environ.get("MARY_MLX_STAGE1_STEPS") or "").strip()
        steps2 = (os.environ.get("MARY_MLX_STAGE2_STEPS") or "").strip()
        if steps1:
            command += ["--stage1-steps", str(int(steps1))]
        if steps2:
            command += ["--stage2-steps", str(int(steps2))]
        if _env_flag("MARY_MLX_ENHANCE_PROMPT"):
            command.append("--enhance-prompt")
        negative = (os.environ.get("MARY_MLX_NEGATIVE") or "").strip()
        if negative:
            command += ["--negative-prompt", negative]
            if mode == "distilled":
                command.append("--nag")
        extra = (os.environ.get("MARY_MLX_EXTRA_ARGS") or "").strip()
        if extra:
            command += shlex.split(extra)
        return command


UNION_CONTROL_LORA = "Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control"


@dataclass(frozen=True)
class Ltx23ControlBackend(Ltx23MlxBackend):
    """LTX-2.3 с управляющим видео (глубина черновика Blender), DECISIONS §4.37.

    Выбирается не env-ом, а самой job. Одна стадия в полном размере: во второй стадии
    обычного пайплайна контроль не действует, и картинка от черновика отходит.
    """

    control_video: Path = Path()
    strength: float = 1.0

    def build_command(self, *, image, prompt, width, height, frames, fps, seed, output, anchors=()):
        return [
            str(self.python), str(Path(__file__).resolve().parent / "mlx_direct_cli.py"), "ic-lora",
            "--model", self.model,
            "--lora", UNION_CONTROL_LORA, "1.0",
            "--video-conditioning", str(self.control_video), str(self.strength),
            "--image", str(image), "0", "1.0",
            *anchor_args(anchors),
            "-W", str(width), "-H", str(height),
            "-f", str(frames), "--frame-rate", str(fps),
            "--seed", str(seed),
            "--prompt", prompt,
            "-o", str(output),
            "--single-stage", "--low-ram",
        ]


def control_backend(control_video: Path, strength: float) -> Ltx23ControlBackend:
    """Рендер по глубине черновика. На LTX-2.5 — та же LoRA Union Control от 2.3.

    Своей Union Control у 2.5 нет; проверка 2026-12-25 на шоте 7 «Няньки» (шаг, ведро, падение):
    2.5 с LoRA от 2.3 идёт по глубине так же, как 2.3 (`runtime/spikes/nanny_milk/ctl/`).
    """

    try:
        default = selected_backend()
    except ValueError:
        default = None
    if default is not None and default.name == "ltx25":
        return Ltx23ControlBackend(
            name="ltx25control",
            model=ltx25_model(),
            workflow_version="ltx25-mlx-union-control-v1",
            quantization="int8-g64",
            control_video=control_video,
            strength=strength,
        )
    return Ltx23ControlBackend(
        name="ltx23control",
        model=os.environ.get("MARY_MLX_MODEL", LTX23_MODEL),
        workflow_version="ltx23-mlx-union-control-v1",
        quantization=os.environ.get("MARY_MLX_QUANT", "int4-g64"),
        control_video=control_video,
        strength=strength,
    )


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

    def build_command(self, *, image, prompt, width, height, frames, fps, seed, output, anchors=()):
        if anchors:
            raise ValueError("Kandinsky 6 не принимает дополнительные якоря")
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
    "ltx23mlx": Ltx23MlxBackend(
        name="ltx23mlx",
        model=os.environ.get("MARY_MLX_MODEL", "dgrauet/ltx-2.3-mlx-q4"),
        workflow_version="ltx23-mlx-direct-cli-v1",
        quantization=os.environ.get("MARY_MLX_QUANT", "int4-g64"),
    ),
    # 2026-12-25: открытый пак mlx-community читается штатной ltx_pipelines_mlx 0.18 — тот же
    # путь, что ltx23mlx (патчи Mary, --low-ram); форк MrMofer больше не нужен.
    "ltx25": Ltx23MlxBackend(
        name="ltx25",
        model=ltx25_model(),
        workflow_version="ltx25-mlx-direct-cli-v1",
        quantization="int8-g64",
    ),
    "k6lite": Kandinsky6Backend(
        name="k6lite",
        model="kandinskylab/Kandinsky-6.0-Lite-distill-5s (VVladTech MLX)",
        workflow_version="bench-k6lite-distill-mlx-cli-v1",
        quantization="bf16",
    ),
}


def anchored_backend() -> CliBackend:
    """Бэкенд для рендера с конечным кадром (§4.38): ComfyUI-нода берёт один кадр."""

    backend = selected_backend()
    if backend is None:
        return BACKENDS["ltx23mlx"]
    if not backend.supports_anchors:
        raise ValueError(f"MARY_VIDEO_BACKEND={backend.name} не принимает конечный кадр")
    return backend


def selected_backend(value: str | None = None) -> CliBackend | None:
    """`None` — путь LTX-2.3/ComfyUI (явный `ltx23` или нет весов 2.5)."""

    name = (value if value is not None else os.environ.get("MARY_VIDEO_BACKEND", "")).strip().lower()
    if not name:
        name = default_backend_name()
    if name == DEFAULT_BACKEND:
        return None
    try:
        return BACKENDS[name]
    except KeyError as error:
        raise ValueError(f"неизвестный MARY_VIDEO_BACKEND={name!r}; есть: {', '.join(BACKENDS)}") from error
