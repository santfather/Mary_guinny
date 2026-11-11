"""STAGE 3.5: reproducible seam metrics for continuation (CPU-only).

Сравнивает истинный seam: последний кадр источника и frame 0 продолжения.
Метрика не является семантической сегментацией: mask = пиксели, изменившиеся
относительно source last. Поэтому confidence снижается при глобальном сдвиге,
пустом кадре и объекте, касающемся границы (обрезанный объект).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops

ALGORITHM_VERSION = "seam_mask_v1"


@dataclass(frozen=True)
class SeamThresholds:
    area_min: float = 0.01
    area_max: float = 0.40
    centroid_max: float = 0.08
    border_max: float = 0.05
    center_offset_max: float = 0.25
    min_confidence: str = "medium"


def _mask_stats(mask: Image.Image) -> tuple[float, float, float, float]:
    width, height = mask.size
    pixels = mask.load()
    total = 0
    border = 0
    sum_x = 0.0
    sum_y = 0.0
    for y in range(height):
        for x in range(width):
            if pixels[x, y] < 128:
                continue
            total += 1
            sum_x += x
            sum_y += y
            if x < 2 or y < 2 or x >= width - 2 or y >= height - 2:
                border += 1
    area_ratio = total / (width * height)
    if total == 0:
        return 0.0, 0.0, 0.0, 0.0
    return area_ratio, (sum_x / total) / width, (sum_y / total) / height, border / total


def compare_seam(
    source_last: Image.Image,
    continuation_first: Image.Image,
    *,
    diff_threshold: int = 24,
) -> dict[str, object]:
    source = source_last.convert("RGB")
    continuation = continuation_first.convert("RGB")
    limitations: list[str] = []
    if continuation.size != source.size:
        limitations.append("size_mismatch_resized")
        continuation = continuation.resize(source.size, Image.Resampling.LANCZOS)
    diff = ImageChops.difference(source, continuation).convert("L")
    mask = diff.point(lambda value: 255 if value >= diff_threshold else 0)
    area_ratio, centroid_x, centroid_y, border_ratio = _mask_stats(mask)
    bbox = mask.getbbox()
    normalized_bbox = (
        [
            round(bbox[0] / source.width, 4),
            round(bbox[1] / source.height, 4),
            round(bbox[2] / source.width, 4),
            round(bbox[3] / source.height, 4),
        ]
        if bbox is not None
        else None
    )
    histogram = diff.histogram()
    total_pixels = source.width * source.height
    mean_diff = sum(index * count for index, count in enumerate(histogram)) / total_pixels
    max_diff = max(index for index, count in enumerate(histogram) if count) if total_pixels else 0
    center_offset = (
        ((centroid_x - 0.5) ** 2 + (centroid_y - 0.5) ** 2) ** 0.5
        if area_ratio > 0
        else None
    )

    confidence = "high"
    if limitations:
        confidence = "low"
    if area_ratio < 0.005:
        confidence = "low"
        limitations.append("no_detected_change")
    elif area_ratio > 0.60:
        confidence = "low"
        limitations.append("global_change")
    if border_ratio > 0.20:
        confidence = "low"
        limitations.append("foreground_touches_border")
    if confidence == "high" and (area_ratio > 0.30 or border_ratio > 0.08):
        confidence = "medium"

    return {
        "algorithm_version": ALGORITHM_VERSION,
        "source_size": [source.width, source.height],
        "continuation_size": list(continuation_first.size),
        "area_ratio": round(area_ratio, 4),
        "centroid": [round(centroid_x, 4), round(centroid_y, 4)] if area_ratio > 0 else None,
        "center_offset": round(center_offset, 4) if center_offset is not None else None,
        "bbox": normalized_bbox,
        "border_ratio": round(border_ratio, 4),
        "mean_diff": round(mean_diff, 2),
        "max_diff": int(max_diff),
        "confidence": confidence,
        "limitations": sorted(set(limitations)),
    }


def evaluate_seam(
    metrics: dict[str, object], thresholds: SeamThresholds | None = None
) -> dict[str, object]:
    thresholds = thresholds or SeamThresholds()
    area = float(metrics.get("area_ratio") or 0.0)
    centroid = metrics.get("centroid")
    border = float(metrics.get("border_ratio") or 0.0)
    center_offset = metrics.get("center_offset")
    confidence = str(metrics.get("confidence") or "low")
    centroid_ok = False
    if isinstance(centroid, list) and len(centroid) == 2:
        centroid_ok = all(
            abs(float(value) - 0.5) <= thresholds.centroid_max for value in centroid
        )
    confidence_ok = (
        confidence == "high"
        or (confidence == "medium" and thresholds.min_confidence in ("medium", "low"))
        or (confidence == "low" and thresholds.min_confidence == "low")
    )
    checks = {
        "area_in_range": thresholds.area_min <= area <= thresholds.area_max,
        "border_ok": border <= thresholds.border_max,
        "center_offset_ok": (
            center_offset is not None and float(center_offset) <= thresholds.center_offset_max
        ),
        "centroid_axis_ok": centroid_ok,
        "confidence_ok": confidence_ok,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "thresholds": {
            "area_min": thresholds.area_min,
            "area_max": thresholds.area_max,
            "centroid_max": thresholds.centroid_max,
            "border_max": thresholds.border_max,
            "center_offset_max": thresholds.center_offset_max,
            "min_confidence": thresholds.min_confidence,
        },
        "algorithm_version": ALGORITHM_VERSION,
        # Метрика — только повод для human review, не автоматический approve.
        "visual_acceptance_required": True,
    }


def compare_paths(
    source_last: Path, continuation_first: Path, *, diff_threshold: int = 24
) -> dict[str, object]:
    with Image.open(source_last) as source, Image.open(continuation_first) as continuation:
        return compare_seam(source, continuation, diff_threshold=diff_threshold)
