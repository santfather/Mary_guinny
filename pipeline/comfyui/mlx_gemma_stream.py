"""Послойное кодирование Gemma 3 для LTX-2.3 (MARY_GEMMA_STREAM=1).

Идея из Phosphene ltx_lowram.py (MIT): веса Gemma читаются слоем, слой
материализуется, затем веса слоя освобождаются; все 49 скрытых состояний
остаются. Коннектор грузится после Gemma. Порядок операций и примитивы —
как в GemmaLanguageModel.get_all_hidden_states, иначе эмбеддинги поплывут.

Патч ставится на GemmaLanguageModel.load/encode_all_layers и
PromptEncoder.load/encode. Выключенный флаг и Gemma 4 (LTX-2.5) идут
оригинальным путём. Вызывается из узла ComfyUI после кэша промпта.
"""

from __future__ import annotations

import os
import sys
from typing import Any

ENV = "MARY_GEMMA_STREAM"
EXPECTED_VERSION = "0.18.0"


def _mx() -> Any:
    import mlx.core as mx

    return mx


def _version() -> str:
    import importlib.metadata as metadata

    try:
        return metadata.version("ltx-pipelines-mlx")
    except metadata.PackageNotFoundError:
        return "unknown"


def _materialize(*trees: Any) -> None:
    from mlx.utils import tree_flatten

    mx = _mx()
    arrays = []
    for tree in trees:
        if isinstance(tree, mx.array):
            arrays.append(tree)
        elif tree is not None:
            arrays.extend(value for _key, value in tree_flatten(tree) if isinstance(value, mx.array))
    if arrays:
        mx.eval(arrays)


def _free() -> None:
    try:
        _mx().clear_cache()
    except Exception:
        pass


class UseOnce:
    """Один слой: загрузить веса, посчитать, материализовать, освободить."""

    __slots__ = ("_module", "_name")

    def __init__(self, module: Any, name: str) -> None:
        object.__setattr__(self, "_module", module)
        object.__setattr__(self, "_name", name)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        module = object.__getattribute__(self, "_module")
        if module is None:
            raise RuntimeError(f"streamed {self._name} used twice")
        _materialize(module.parameters())
        output = module(*args, **kwargs)
        _materialize(output)
        object.__setattr__(self, "_module", None)
        _free()
        return output

    def __getattr__(self, name: str) -> Any:
        module = object.__getattribute__(self, "_module")
        if module is None:
            raise AttributeError(name)
        return getattr(module, name)


def wrap_layers(inner: Any) -> bool:
    """Заменить embed_tokens и layers на UseOnce; idempotent."""
    if getattr(inner, "_mary_gemma_stream", False):
        return False
    if hasattr(inner, "embed_tokens") and not isinstance(inner.embed_tokens, UseOnce):
        inner.embed_tokens = UseOnce(inner.embed_tokens, "embed_tokens")
    layers = getattr(inner, "layers", None)
    if layers is None:
        raise RuntimeError("Gemma model has no layers")
    inner.layers = [
        layer if isinstance(layer, UseOnce) else UseOnce(layer, f"layer {index}")
        for index, layer in enumerate(layers)
    ]
    inner._mary_gemma_stream = True
    return True


def _inner_model(model: Any) -> Any:
    inner = model
    for attr in ("model", "language_model", "model"):
        if hasattr(inner, attr):
            inner = getattr(inner, attr)
        if hasattr(inner, "embed_tokens"):
            break
    if not hasattr(inner, "embed_tokens"):
        raise RuntimeError("Cannot find embed_tokens in the model hierarchy")
    return inner


def stream_hidden_states(model: Any, token_ids: Any, attention_mask: Any | None = None) -> list[Any]:
    """Точная копия get_all_hidden_states, но слои — UseOnce."""
    if model._model is None:
        raise RuntimeError("Model not loaded. Call load() first.")
    model._ensure_metal_headroom()
    mx = _mx()
    inner = _inner_model(model._model)
    wrap_layers(inner)

    h = inner.embed_tokens(token_ids)
    hidden_size = h.shape[-1]
    h = h * mx.array(hidden_size**0.5, dtype=mx.bfloat16).astype(h.dtype)
    states = [h]

    T = token_ids.shape[1]
    causal_mask = mx.triu(mx.full((T, T), -1e9, dtype=mx.bfloat16), k=1)
    if attention_mask is not None:
        pad_mask = (1 - attention_mask[:, None, None, :].astype(mx.bfloat16)) * -1e9
        combined_mask = causal_mask[None, None, :, :] + pad_mask
    else:
        combined_mask = causal_mask[None, None, :, :]

    for layer in inner.layers:
        h = layer(h, mask=combined_mask, cache=None)
        if isinstance(h, tuple):
            h = h[0]
        states.append(h)
        mx.eval(h)
    return states


def _load_connector(pe: Any) -> None:
    from ltx_core_mlx.model.transformer.model import LTXModelConfig
    from ltx_core_mlx.text_encoders.gemma.feature_extractor import GemmaFeaturesExtractorV2
    from ltx_core_mlx.utils.weights import load_split_safetensors

    double_precision_rope = LTXModelConfig.from_checkpoint_dir(pe.model_dir).double_precision_rope
    pe._feature_extractor = GemmaFeaturesExtractorV2(double_precision_rope=double_precision_rope)
    weights = load_split_safetensors(pe.model_dir / "connector.safetensors", prefix="connector.")
    pe._feature_extractor.connector.load_weights(list(weights.items()))
    _free()




class _OneSideProjection:
    """Тот же TextEmbeddingProjection, но video/audio веса не живут вместе."""

    def __init__(self, projection: Any) -> None:
        self._projection = projection

    def __call__(self, hidden_states: Any):
        import math

        projection = self._projection
        if projection is None:
            raise RuntimeError("streamed text projection used twice")
        outputs = []
        for name in ("video_aggregate_embed", "audio_aggregate_embed"):
            linear = projection[name]
            _materialize(linear.parameters())
            scale = math.sqrt(linear.weight.shape[0] / projection.embedding_dim)
            value = linear(hidden_states * scale)
            _materialize(value)
            outputs.append(value)
            projection.pop(name, None)
            del linear
            _free()
        self._projection = None
        return outputs[0], outputs[1]


def stream_connector(pe: Any) -> None:
    """Обернуть проекцию и 8 блоков каждого коннектора в UseOnce."""
    connector = pe._feature_extractor.connector
    connector.text_embedding_projection = _OneSideProjection(connector.text_embedding_projection)
    for side in ("video_embeddings_connector", "audio_embeddings_connector"):
        blocks = getattr(getattr(connector, side), "transformer_1d_blocks", None)
        if blocks is None:
            continue
        setattr(
            getattr(connector, side),
            "transformer_1d_blocks",
            [block if isinstance(block, UseOnce) else UseOnce(block, f"{side} block {index}")
             for index, block in enumerate(blocks)],
        )


def stream_encode(pe: Any, prompt: str, max_length: int) -> tuple[list[Any], Any, Any, Any]:
    """Gemma послойно, затем коннектор; возвращает hidden, mask, video, audio."""
    from ltx_core_mlx.text_encoders.gemma.encoders.base_encoder import GemmaLanguageModel

    pe._encoder_kind = "gemma3"
    if pe._text_encoder is None:
        pe._text_encoder = GemmaLanguageModel()
        pe._text_encoder.load(pe.gemma_model_id)
    hidden, mask = pe._text_encoder.encode_all_layers(prompt, max_length=max_length)
    _materialize(hidden, mask)
    pe._text_encoder = None
    _free()
    _load_connector(pe)
    stream_connector(pe)
    video, audio = pe._feature_extractor(hidden, attention_mask=mask)
    _materialize(video, audio)
    return hidden, mask, video, audio


def install(
    *,
    env: dict[str, str] | None = None,
    version: str | None = None,
) -> str:
    e = env if env is not None else os.environ
    if str(e.get(ENV, "0")).strip() != "1":
        return "off"
    current = version or _version()
    if current != EXPECTED_VERSION:
        reason = f"unsupported ltx-pipelines-mlx {current!r}, expected {EXPECTED_VERSION}"
        print(f"[mary gemma-stream] {reason}", file=sys.stderr, flush=True)
        return reason
    try:
        from ltx_core_mlx.text_encoders.gemma.encoders.base_encoder import GemmaLanguageModel
        from ltx_pipelines_mlx.utils.blocks import PromptEncoder
    except Exception as exc:  # noqa: BLE001
        reason = f"import failed: {exc}"
        print(f"[mary gemma-stream] {reason}", file=sys.stderr, flush=True)
        return reason
    if getattr(GemmaLanguageModel, "_MARY_GEMMA_STREAM", False):
        return "already-patched"
    original_load = GemmaLanguageModel.load
    original_encode_all = GemmaLanguageModel.encode_all_layers
    original_pe_load = PromptEncoder.load
    original_pe_encode = PromptEncoder.encode

    def load(self: Any, model_path: str | None = None) -> None:
        from mlx_lm import load as mlx_lm_load

        path = model_path or self._model_path
        if path is None:
            raise ValueError("model_path must be provided")
        self._model, self._tokenizer = mlx_lm_load(path, lazy=True)
        self._model_path = str(path)

    def encode_all_layers(self: Any, text: str, max_length: int = 1024):
        token_ids, attention_mask = self.tokenize(text, max_length)
        return stream_hidden_states(self, token_ids, attention_mask), attention_mask

    def pe_load(self: Any) -> None:
        from ltx_core_mlx.text_encoders.gemma.encoders.encoder_configurator import select_text_encoder

        self._encoder_kind = select_text_encoder(self.model_dir)
        if self._encoder_kind == "gemma4":
            return original_pe_load(self)
        if self._text_encoder is None:
            self._text_encoder = GemmaLanguageModel()
            self._text_encoder.load(self.gemma_model_id)

    def pe_encode(self: Any, prompt: str):
        from ltx_core_mlx.text_encoders.gemma.encoders.encoder_configurator import select_text_encoder

        if self._encoder_kind is None:
            self._encoder_kind = select_text_encoder(self.model_dir)
        if self._encoder_kind == "gemma4":
            return original_pe_encode(self, prompt)
        max_length = int(os.environ.get("LTX2_GEMMA_MAX_LENGTH", "1024"))
        _hidden, _mask, video, audio = stream_encode(self, prompt, max_length)
        return video, audio

    GemmaLanguageModel.load = load
    GemmaLanguageModel.encode_all_layers = encode_all_layers
    GemmaLanguageModel._MARY_GEMMA_STREAM = True
    GemmaLanguageModel._MARY_GEMMA_ORIGINAL_LOAD = original_load
    GemmaLanguageModel._MARY_GEMMA_ORIGINAL_ENCODE_ALL = original_encode_all
    PromptEncoder.load = pe_load
    PromptEncoder.encode = pe_encode
    PromptEncoder._MARY_GEMMA_STREAM = True
    PromptEncoder._MARY_GEMMA_ORIGINAL_LOAD = original_pe_load
    PromptEncoder._MARY_GEMMA_ORIGINAL_ENCODE = original_pe_encode
    return "patched"
