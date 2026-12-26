"""Логика послойного Gemma 3 без реальной модели (CPU-фейки)."""

from __future__ import annotations

from typing import Any

import pytest

from pipeline.comfyui import mlx_gemma_stream as stream


class Arr:
    def __init__(self, value: str = "x") -> None:
        self.value = value


class FakeMX:
    def eval(self, *args: Any) -> None:
        return None

    def clear_cache(self) -> None:
        return None

    class array:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            pass


class FakeLayer:
    def __init__(self, name: str, calls: list[str]) -> None:
        self.name = name
        self.calls = calls

    def parameters(self):
        return {"w": Arr(self.name)}

    def __call__(self, x, **_kwargs):
        self.calls.append(self.name)
        return x


class FakeInner:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.embed_tokens = FakeLayer("embed", self.calls)
        self.layers = [FakeLayer("l0", self.calls), FakeLayer("l1", self.calls)]


def test_wrap_layers_is_lazy_and_idempotent(monkeypatch) -> None:
    monkeypatch.setattr(stream, "_mx", lambda: FakeMX())
    monkeypatch.setattr(stream, "_materialize", lambda *args: None)
    monkeypatch.setattr(stream, "_free", lambda: None)
    inner = FakeInner()
    assert stream.wrap_layers(inner) is True
    assert isinstance(inner.embed_tokens, stream.UseOnce)
    assert all(isinstance(layer, stream.UseOnce) for layer in inner.layers)
    assert stream.wrap_layers(inner) is False
    inner.embed_tokens(Arr())
    inner.layers[0](Arr())
    inner.layers[1](Arr())
    assert inner.calls == ["embed", "l0", "l1"]
    with pytest.raises(RuntimeError):
        inner.layers[0](Arr())


def test_install_off_does_not_import_engine() -> None:
    assert stream.install(env={}) == "off"


def test_install_unknown_version_does_not_patch() -> None:
    status = stream.install(env={stream.ENV: "1"}, version="0.17.0")
    assert "unsupported" in status


def test_use_once_requires_two_calls_to_raise(monkeypatch) -> None:
    monkeypatch.setattr(stream, "_mx", lambda: FakeMX())
    monkeypatch.setattr(stream, "_materialize", lambda *args: None)
    monkeypatch.setattr(stream, "_free", lambda: None)
    calls: list[str] = []
    layer = FakeLayer("only", calls)
    once = stream.UseOnce(layer, "only")
    assert once(Arr()).value == "x"
    assert calls == ["only"]
    with pytest.raises(RuntimeError):
        once(Arr())
