"""STAGE 3.5: seam metrics (CPU, synthetic images)."""

from __future__ import annotations

from PIL import Image, ImageDraw

from app.continuation_metrics import (
    ALGORITHM_VERSION,
    SeamThresholds,
    compare_seam,
    evaluate_seam,
)


def _frame(color: str = "black") -> Image.Image:
    return Image.new("RGB", (100, 100), color)


def test_identical_frames_are_low_confidence_and_fail() -> None:
    metrics = compare_seam(_frame(), _frame())
    assert metrics["algorithm_version"] == ALGORITHM_VERSION
    assert metrics["area_ratio"] == 0.0
    assert metrics["confidence"] == "low"
    assert "no_detected_change" in metrics["limitations"]
    assert evaluate_seam(metrics)["passed"] is False


def test_shifted_rectangle_has_centroid_and_bbox() -> None:
    source = _frame()
    continuation = _frame()
    ImageDraw.Draw(source).rectangle((20, 30, 40, 50), fill="white")
    ImageDraw.Draw(continuation).rectangle((24, 32, 44, 52), fill="white")
    metrics = compare_seam(source, continuation)
    assert metrics["area_ratio"] > 0
    assert metrics["centroid"] is not None
    assert metrics["bbox"] is not None
    assert metrics["confidence"] in ("medium", "high")
    # Метрика лишь рекомендует; human approval обязателен.
    assert evaluate_seam(metrics)["visual_acceptance_required"] is True


def test_border_object_is_low_confidence() -> None:
    source = _frame()
    continuation = _frame()
    ImageDraw.Draw(continuation).rectangle((0, 0, 2, 40), fill="white")
    metrics = compare_seam(source, continuation)
    assert metrics["border_ratio"] > 0
    assert "foreground_touches_border" in metrics["limitations"]
    assert metrics["confidence"] == "low"


def test_size_mismatch_is_explicit_limitation() -> None:
    source = _frame()
    continuation = Image.new("RGB", (50, 50), "black")
    metrics = compare_seam(source, continuation)
    assert "size_mismatch_resized" in metrics["limitations"]
    assert metrics["source_size"] == [100, 100]
    assert metrics["continuation_size"] == [50, 50]


def test_thresholds_are_configurable() -> None:
    source = _frame()
    continuation = _frame()
    ImageDraw.Draw(continuation).rectangle((40, 40, 60, 60), fill="white")
    metrics = compare_seam(source, continuation)
    strict = evaluate_seam(metrics, SeamThresholds(area_max=0.01))
    lenient = evaluate_seam(metrics, SeamThresholds(area_max=0.9))
    assert strict["passed"] is False
    assert lenient["passed"] is True
