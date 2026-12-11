"""Deterministic acting directions for LTX and TTS tags (WP-DIRECTION...).

The performance source (director-skills, MIT) describes subtext -> observable
signals in before/during/after order. Mary does not ask the model to name an
emotion: this module maps a small set of intents to visible/audible signals,
keeps at most two short English phrases for LTX, and returns TTS tags separately
(SCENE_DIRECTION_RULES §3a). It is a pure function; default off unless the API
caller explicitly supplies performance_direction.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Observable phrases: before the line, while speaking, after the line.
INTENTS: dict[str, tuple[str, str, str]] = {
    "anger": (
        "his jaw tightens and his breathing slows",
        "he speaks low and even, without raising his voice",
        "he keeps his eyes on the other person for a beat",
    ),
    "hurt": (
        "his lips press together and one breath catches",
        "he speaks quietly, his voice thinning at the end",
        "he looks away and swallows once",
    ),
    "playful": (
        "his eyes brighten and one corner of his mouth lifts",
        "he speaks lightly, with a small laugh at the end",
        "he tilts his head and holds the look",
    ),
    "tired": (
        "his shoulders lower and he blinks slowly",
        "he speaks flatly, barely moving his lips",
        "he exhales and stays still",
    ),
    "fear": (
        "his breath turns shallow and his eyes stay on the other person",
        "he speaks in a low, uneven voice",
        "he does not move after the line",
    ),
    "firm": (
        "his chin lifts slightly",
        "he speaks evenly and stops cleanly",
        "he holds still",
    ),
}

DEFAULT = (
    "he pauses for a moment before speaking",
    "he speaks quietly and evenly",
    "he stays still after the line",
)

TTS_BY_INTENT: dict[str, tuple[str, ...]] = {
    "anger": ("[quietly]", "[firmly]"),
    "hurt": ("[quietly]", "[tired]"),
    "playful": ("[lightly]", "[curious]"),
    "tired": ("[quietly]", "[flatly]"),
    "fear": ("[quietly]", "[nervously]"),
    "firm": ("[firmly]",),
}

FORBIDDEN = (
    "angry", "anger", "sad", "sadness", "flirt", "sly", "emotion",
    "afraid", "fear", "playful", "tired", "hurt",
)


@dataclass(frozen=True)
class PerformanceDirection:
    ltx_performance: str
    tts_tags: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _intent_key(intent: str) -> str:
    low = intent.strip().lower()
    for key in INTENTS:
        if key in low:
            return key
    return ""


def direct(
    character: str,
    intent: str,
    subtext: str = "",
    line: str = "",
    duration_s: float = 0.0,
    action_count: int = 1,
) -> PerformanceDirection:
    """Return up to two visible phrases, TTS tags, and deterministic warnings."""
    key = _intent_key(intent)
    before, during, after = INTENTS.get(key, DEFAULT)
    who = character.strip() or "the character"
    # Keep it to two short sentences; the afterbeat is the second one. The
    # before/during phrase carries the line's delivery, after is residual.
    ltx = f"Before speaking, {who} {before}. As {who} speaks, {during}; after the line, {after}."
    tags = list(TTS_BY_INTENT.get(key, ("[quietly]",)))
    warnings: list[str] = []
    if duration_s > 4.0:
        warnings.append("line_or_shot_longer_than_4s")
    if action_count > 1:
        warnings.append("more_than_one_action")
    if not line.strip():
        warnings.append("empty_line")
    # Subtext is intentionally not echoed; it selects the same psychological
    # cause as the intent. Unknown intent falls back without inventing a label.
    _ = subtext
    return PerformanceDirection(ltx_performance=ltx, tts_tags=tags, warnings=warnings)
