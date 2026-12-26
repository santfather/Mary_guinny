"""Кэш эмбеддингов промпта для DistilledPipeline LTX-2.3 (Gemma 3).

Маршрутизация: `MARY_PROMPT_CACHE=1` включает патч. Без флага модуль не трогает
класс. Кэш — точная функция (промпт, веса Gemma/коннектора, max_length, dtype,
версия пайплайна), поэтому попадание возвращает те же массивы без загрузки
Gemma и коннектора; математика кодирования не меняется.

Патч ставится на `DistilledPipeline._load_text_encoder` / `_encode_text`
(ltx-pipelines-mlx 0.18.0). Для LTX-2.5 (`_is_25`) и любых других пайплайнов
вызывается оригинал. Вызывается из узла ComfyUI при загрузке.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from collections import OrderedDict
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any

ENV = "MARY_PROMPT_CACHE"
EXPECTED_VERSION = "0.18.0"
MAX_ITEMS = 8
DEFAULT_MAX_LENGTH = 1024


def _mx() -> Any:
    import mlx.core as mx

    return mx


def _version() -> str:
    import importlib.metadata as metadata

    try:
        return metadata.version("ltx-pipelines-mlx")
    except metadata.PackageNotFoundError:
        return "unknown"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _cache_dir(custom: Path | None = None) -> Path:
    return custom or (_repo_root() / "runtime" / "cache" / "prompt_embeds")


def _connector_facts(model_dir: Path) -> dict[str, int]:
    path = Path(model_dir) / "connector.safetensors"
    try:
        stat = path.stat()
    except OSError:
        return {"size": -1, "mtime_ns": -1}
    return {"size": int(stat.st_size), "mtime_ns": int(stat.st_mtime_ns)}


def key_payload(
    pipeline: Any,
    text: str,
    *,
    version: str,
    env: dict[str, str] | None = None,
) -> dict[str, object]:
    """Все входы, от которых зависят эмбеддинги; JSON-канонический ключ."""

    e = env if env is not None else os.environ
    pe = pipeline.prompt_encoder
    model_dir = Path(str(pe.model_dir))
    return {
        "text": text,
        "gemma_model_id": str(pe.gemma_model_id),
        "model_dir": str(model_dir),
        "connector": _connector_facts(model_dir),
        "max_length": int(e.get("LTX2_GEMMA_MAX_LENGTH", str(DEFAULT_MAX_LENGTH))),
        "compute_dtype": e.get("LTX2_COMPUTE_DTYPE", "default"),
        "ltx_pipelines_version": version,
        "encoder_kind": "gemma3",
    }


def embedding_key(
    pipeline: Any,
    text: str,
    *,
    version: str | None = None,
    env: dict[str, str] | None = None,
) -> str:
    payload = key_payload(pipeline, text, version=version or _version(), env=env)
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _log(hit: bool, source: str, key: str, encode_s: float) -> None:
    line = {
        "hit": hit,
        "source": source,
        "key": key[:12],
        "encode_s": round(float(encode_s), 3),
    }
    print(f"MARY_PROMPT_CACHE {json.dumps(line, ensure_ascii=False, sort_keys=True)}", flush=True)


class PromptEmbeddingCache:
    """LRU в памяти + safetensors на диске; битый файл = промах."""

    def __init__(self, directory: Path | None = None, mx_module: Any | None = None) -> None:
        self.directory = _cache_dir(directory)
        self._mx = mx_module
        self._memory: OrderedDict[str, tuple[Any, Any]] = OrderedDict()

    def _mx_module(self) -> Any:
        return self._mx if self._mx is not None else _mx()

    def path(self, key: str) -> Path:
        return self.directory / f"{key}.safetensors"

    def get_memory(self, key: str) -> tuple[Any, Any] | None:
        item = self._memory.get(key)
        if item is None:
            return None
        self._memory.move_to_end(key)
        return item

    def put_memory(self, key: str, video: Any, audio: Any) -> None:
        self._memory[key] = (video, audio)
        self._memory.move_to_end(key)
        while len(self._memory) > MAX_ITEMS:
            self._memory.popitem(last=False)

    def save_disk(self, key: str, video: Any, audio: Any, metadata: dict[str, object]) -> bool:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.path(key)
        tmp = path.with_name(path.name + ".tmp.safetensors")
        try:
            self._mx_module().save_safetensors(
                str(tmp),
                {"video": video, "audio": audio},
                metadata={k: str(v) for k, v in metadata.items()},
            )
            os.replace(tmp, path)
            return True
        except Exception as exc:  # noqa: BLE001 — кэш не должен ломать рендер
            print(f"[mary prompt-cache] disk save failed: {exc}", file=sys.stderr, flush=True)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    def load_disk(self, key: str, metadata: dict[str, object]) -> tuple[Any, Any] | None:
        path = self.path(key)
        if not path.is_file():
            return None
        try:
            loaded = self._mx_module().load(str(path), return_metadata=True)
            if isinstance(loaded, tuple) and len(loaded) == 2:
                arrays, meta = loaded
            else:
                return None
            expected = {k: str(v) for k, v in metadata.items()}
            if not isinstance(meta, dict) or any(str(meta.get(k)) != v for k, v in expected.items()):
                path.unlink(missing_ok=True)
                return None
            video, audio = arrays.get("video"), arrays.get("audio")
            if video is None or audio is None:
                path.unlink(missing_ok=True)
                return None
            return video, audio
        except Exception:  # noqa: BLE001 — битый файл не должен ронять рендер
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def clear(self) -> None:
        self._memory.clear()


CACHE = PromptEmbeddingCache()


def install(
    pipeline_cls: Any | None = None,
    *,
    env: dict[str, str] | None = None,
    version: str | None = None,
    cache: PromptEmbeddingCache | None = None,
    mx_module: Any | None = None,
) -> str:
    """Идемпотентно установить патч. Возвращает статус для лога узла."""

    e = env if env is not None else os.environ
    if str(e.get(ENV, "0")).strip() != "1":
        return "off"
    current_version = version or _version()
    if current_version != EXPECTED_VERSION:
        reason = f"unsupported ltx-pipelines-mlx {current_version!r}, expected {EXPECTED_VERSION}"
        print(f"[mary prompt-cache] {reason}", file=sys.stderr, flush=True)
        return reason
    if pipeline_cls is None:
        try:
            from ltx_pipelines_mlx.distilled import DistilledPipeline as pipeline_cls  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001 — узел должен грузиться без патча
            reason = f"pipeline import failed: {exc}"
            print(f"[mary prompt-cache] {reason}", file=sys.stderr, flush=True)
            return reason
    if getattr(pipeline_cls, "_MARY_PROMPT_CACHE_INSTALLED", False):
        return "already-patched"
    if not hasattr(pipeline_cls, "_load_text_encoder") or not hasattr(pipeline_cls, "_encode_text"):
        reason = "DistilledPipeline methods not found"
        print(f"[mary prompt-cache] {reason}", file=sys.stderr, flush=True)
        return reason

    original_load = pipeline_cls._load_text_encoder
    original_encode = pipeline_cls._encode_text
    cache_obj = cache or CACHE
    mx_obj = mx_module
    version_value = current_version
    env_value = dict(e)

    @wraps(original_load)
    def load_text_encoder(self: Any) -> None:
        if getattr(self, "_is_25", False):
            return original_load(self)
        # На попадании Gemma не грузится; на промахе _encode_text загрузит её сам.
        self._mary_prompt_cache_pending = True
        return None

    @wraps(original_encode)
    def encode_text(self: Any, text: str) -> tuple[Any, Any]:
        if getattr(self, "_is_25", False):
            return original_encode(self, text)
        metadata = key_payload(self, text, version=version_value, env=env_value)
        key = hashlib.sha256(
            json.dumps(metadata, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        hit = cache_obj.get_memory(key)
        if hit is not None:
            _log(True, "memory", key, 0.0)
            return hit
        disk = cache_obj.load_disk(key, metadata)
        if disk is not None:
            cache_obj.put_memory(key, *disk)
            _log(True, "disk", key, 0.0)
            return disk

        started = time.monotonic()
        original_load(self)
        video, audio = original_encode(self, text)
        mx = mx_obj if mx_obj is not None else _mx()
        mx.eval(video, audio)
        elapsed = time.monotonic() - started
        cache_obj.put_memory(key, video, audio)
        cache_obj.save_disk(key, video, audio, metadata)
        _log(False, "encode", key, elapsed)
        return video, audio

    pipeline_cls._load_text_encoder = load_text_encoder
    pipeline_cls._encode_text = encode_text
    pipeline_cls._MARY_PROMPT_CACHE_INSTALLED = True
    pipeline_cls._MARY_PROMPT_CACHE_ORIGINAL_LOAD = original_load
    pipeline_cls._MARY_PROMPT_CACHE_ORIGINAL_ENCODE = original_encode
    return "patched"
