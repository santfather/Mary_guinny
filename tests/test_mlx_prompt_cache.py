"""Кэш эмбеддингов промпта (pipeline/comfyui/mlx_prompt_cache.py), CPU-фейки."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.comfyui import mlx_prompt_cache as patch
from pipeline.comfyui.mlx_prompt_cache import ENV, PromptEmbeddingCache


class Arr:
    def __init__(self, value: str) -> None:
        self.value = value


class FakeMX:
    def eval(self, *arrays: Any) -> None:
        return None

    def save_safetensors(self, path: str, arrays: dict[str, Arr], metadata: dict[str, str]) -> None:
        Path(path).write_text(
            json.dumps({"arrays": {k: v.value for k, v in arrays.items()}, "metadata": metadata}),
            encoding="utf-8",
        )

    def load(self, path: str, return_metadata: bool = False):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        arrays = {k: Arr(v) for k, v in data["arrays"].items()}
        return arrays, data["metadata"]


class FakePipeline:
    _is_25 = False

    def __init__(self, model_dir: Path, text_suffix: str = "") -> None:
        self.prompt_encoder = type(
            "PE", (), {"model_dir": model_dir, "gemma_model_id": "google/gemma-3-12b-it"}
        )()
        self.loads = 0
        self.encodes = 0
        self.text_suffix = text_suffix

    def _load_text_encoder(self) -> None:
        self.loads += 1

    def _encode_text(self, text: str) -> tuple[Arr, Arr]:
        self.encodes += 1
        return Arr("v:" + text + self.text_suffix), Arr("a:" + text + self.text_suffix)


def _model_dir(tmp_path: Path) -> Path:
    path = tmp_path / "model"
    path.mkdir(exist_ok=True)
    connector = path / "connector.safetensors"
    if not connector.exists():
        connector.write_bytes(b"connector")
    return path


def _install(tmp_path: Path, pipeline_cls=FakePipeline, env=None, version="0.18.0"):
    cache = PromptEmbeddingCache(tmp_path / "cache", FakeMX())
    status = patch.install(
        pipeline_cls,
        env={ENV: "1"} if env is None else env,
        version=version,
        cache=cache,
        mx_module=FakeMX(),
    )
    return status, cache


def test_key_changes_for_every_field(tmp_path: Path, monkeypatch) -> None:
    model = _model_dir(tmp_path)
    p = FakePipeline(model)
    base = patch.embedding_key(p, "hello", version="0.18.0", env={})
    assert base == patch.embedding_key(p, "hello", version="0.18.0", env={})
    assert base != patch.embedding_key(p, "other", version="0.18.0", env={})
    assert base != patch.embedding_key(p, "hello", version="0.18.1", env={})
    assert base != patch.embedding_key(p, "hello", version="0.18.0", env={"LTX2_GEMMA_MAX_LENGTH": "512"})
    assert base != patch.embedding_key(p, "hello", version="0.18.0", env={"LTX2_COMPUTE_DTYPE": "float16"})
    (model / "connector.safetensors").write_bytes(b"changed")
    assert base != patch.embedding_key(p, "hello", version="0.18.0", env={})


def test_disabled_flag_does_not_patch(tmp_path: Path) -> None:
    cls = type("P", (FakePipeline,), {})
    original_load = cls._load_text_encoder
    status, _ = _install(tmp_path, cls, env={})
    assert status == "off"
    assert cls._load_text_encoder is original_load


def test_unknown_version_does_not_patch(tmp_path: Path) -> None:
    cls = type("P", (FakePipeline,), {})
    original = cls._encode_text
    status, _ = _install(tmp_path, cls, version="0.17.0")
    assert "unsupported" in status
    assert cls._encode_text is original


def test_hit_does_not_load_and_miss_loads_once(tmp_path: Path) -> None:
    cls = type("P", (FakePipeline,), {})
    status, _ = _install(tmp_path, cls)
    assert status == "patched"
    assert patch.install(cls, env={ENV: "1"}, version="0.18.0") == "already-patched"
    p = cls(_model_dir(tmp_path))
    p._load_text_encoder()
    v, a = p._encode_text("prompt")
    assert (v.value, a.value) == ("v:prompt", "a:prompt")
    assert (p.loads, p.encodes) == (1, 1)
    p._load_text_encoder()
    v2, a2 = p._encode_text("prompt")
    assert (v2.value, a2.value) == ("v:prompt", "a:prompt")
    assert (p.loads, p.encodes) == (1, 1)


def test_disk_hit_after_memory_clear(tmp_path: Path) -> None:
    cls = type("P", (FakePipeline,), {})
    _, cache = _install(tmp_path, cls)
    p = cls(_model_dir(tmp_path))
    v, a = p._encode_text("disk-prompt")
    assert (p.loads, p.encodes) == (1, 1)
    cache.clear()

    cls2 = type("P2", (FakePipeline,), {})
    _, cache2 = _install(tmp_path, cls2)
    p2 = cls2(_model_dir(tmp_path))
    v2, a2 = p2._encode_text("disk-prompt")
    assert (v2.value, a2.value) == (v.value, a.value)
    assert (p2.loads, p2.encodes) == (0, 0)
    assert len(list((tmp_path / "cache").glob("*.safetensors"))) == 1


def test_corrupt_disk_file_is_miss(tmp_path: Path) -> None:
    cls = type("P", (FakePipeline,), {})
    _, cache = _install(tmp_path, cls)
    p = cls(_model_dir(tmp_path))
    p._encode_text("corrupt-prompt")
    cache.clear()
    for path in (tmp_path / "cache").glob("*.safetensors"):
        path.write_bytes(b"not safetensors")
    cls2 = type("P2", (FakePipeline,), {})
    _install(tmp_path, cls2)
    p2 = cls2(_model_dir(tmp_path))
    p2._encode_text("corrupt-prompt")
    assert (p2.loads, p2.encodes) == (1, 1)
    assert len(list((tmp_path / "cache").glob("*.safetensors"))) == 1


def test_ltx25_falls_back_to_original(tmp_path: Path) -> None:
    cls = type("P", (FakePipeline,), {"_is_25": True})
    _install(tmp_path, cls)
    p = cls(_model_dir(tmp_path))
    p._load_text_encoder()
    p._encode_text("gemma4")
    assert (p.loads, p.encodes) == (1, 1)
    assert not (tmp_path / "cache").exists()


def test_memory_lru_is_eight(tmp_path: Path) -> None:
    cache = PromptEmbeddingCache(tmp_path / "cache", FakeMX())
    for i in range(10):
        cache.put_memory(f"k{i}", Arr(str(i)), Arr(str(i)))
    assert len(cache._memory) == 8
    assert "k0" not in cache._memory and "k1" not in cache._memory
    assert "k9" in cache._memory
