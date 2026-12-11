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
# Placeholders keep pronouns and third-person verb endings explicit: {subj},
# {poss}, {obj}, {s} (he/she), {es} (do/does). Default is singular they.
INTENTS: dict[str, tuple[str, str, str]] = {
    "anger": (
        "{poss} jaw tightens and {poss} breathing slows",
        "{subj} speak{es} low and even, without raising {poss} voice",
        "{subj} keep{s} {poss} eyes on the other person for a beat",
    ),
    "hurt": (
        "{poss} lips press together and one breath catches",
        "{subj} speak{s} quietly, {poss} voice thinning at the end",
        "{subj} look{s} away and swallow{s} once",
    ),
    "playful": (
        "{poss} eyes brighten and one corner of {poss} mouth lifts",
        "{subj} speak{s} lightly, with a small laugh at the end",
        "{subj} tilt{s} {poss} head and hold{s} the look",
    ),
    "tired": (
        "{poss} shoulders lower and {subj} blink{s} slowly",
        "{subj} speak{s} flatly, barely moving {poss} lips",
        "{subj} exhale{s} and stay{s} still",
    ),
    "fear": (
        "{poss} breath turns shallow and {poss} eyes stay on the other person",
        "{subj} speak{s} in a low, uneven voice",
        "{subj} do{es} not move after the line",
    ),
    "firm": (
        "{poss} chin lifts slightly",
        "{subj} speak{s} evenly and stop{s} cleanly",
        "{subj} hold{s} still",
    ),
}

DEFAULT = (
    "{subj} pause{s} for a moment before speaking",
    "{subj} speak{s} quietly and evenly",
    "{subj} stay{s} still after the line",
)

PRONOUN_FORMS: dict[str, tuple[str, str, str, str, str]] = {
    "he": ("he", "his", "him", "s", "es"),
    "she": ("she", "her", "her", "s", "es"),
    "they": ("they", "their", "them", "", ""),
}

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
    pronoun: str = "they",
) -> PerformanceDirection:
    """Return up to two visible phrases, TTS tags, and deterministic warnings.

    ``pronoun`` is explicit ("he"/"she"/"they", default "they") so a female
    character is never described with masculine forms. The final LTX string is
    checked against FORBIDDEN before it is returned.
    """
    key = _intent_key(intent)
    before, during, after = INTENTS.get(key, DEFAULT)
    who = character.strip() or "the character"
    form = PRONOUN_FORMS.get(pronoun, PRONOUN_FORMS["they"])
    subj, poss, obj, s_, es = form
    fmt = {"subj": subj, "poss": poss, "obj": obj, "s": s_, "es": es}
    # Keep it to two short sentences; the afterbeat is the second one. The
    # before/during phrase carries the line's delivery, after is residual.
    ltx = (
        f"Before speaking, {who} {before.format(**fmt)}. "
        f"As {who} speaks, {during.format(**fmt)}; after the line, {after.format(**fmt)}."
    )
    bad = [word for word in FORBIDDEN if word in ltx.lower()]
    if bad:
        raise ValueError(f"performance direction contains forbidden label(s): {bad}")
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
