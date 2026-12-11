"""Cartoon animation principles as observable motion phrases.

The skill source (MIT) describes the principles for animators. Mary uses a
small deterministic vocabulary instead of asking the model to name a principle:
LTX receives only visible motion. Each principle has 2-3 interchangeable
phrasings; a shot gets at most two phrases, chosen by its action kind.

Default is off. The API applies them only when `PromptRevisionCreate` explicitly
sets `cartoon_principles=true` (the `cartoon_principles` preset); this module
never changes a prompt on import.
"""

from __future__ import annotations

import os
from typing import Final

ENV = "MARY_CARTOON_PRINCIPLES"

# Principle -> observable English descriptions. Keep names of principles and
# emotional labels out of the phrases themselves.
PHRASES: Final[dict[str, tuple[str, ...]]] = {
    "anticipation": (
        "a brief small wind-up in the opposite direction before the main move",
        "a short pause and a slight shift back before he starts",
        "his weight settles back for a beat before the action",
    ),
    "squash_stretch": (
        "his body compresses slightly on the pause and extends through the move",
        "the body briefly widens on contact and narrows as it rises",
        "a soft compression at the start, then a light extension along the path",
    ),
    "follow_through": (
        "his ears and coat tails keep swinging for a moment after he stops",
        "the loose cloth and hair continue past the stop and settle",
        "his shoulders finish the turn after his head has stopped",
    ),
    "slow_in_out": (
        "the move starts slowly, crosses the middle quickly, and eases to a stop",
        "a gentle acceleration at the start and a gradual settle at the end",
        "the action gathers speed, then loses it before the final pose",
    ),
    "arc": (
        "his hand travels on a curved path rather than a straight line",
        "the step lands along a slight arc, with the body following",
        "the gesture sweeps out and back in a shallow curve",
    ),
    "secondary_action": (
        "one hand stays on the strap while the other moves",
        "his breathing and a slow blink continue under the main action",
        "the free arm swings once, then settles at his side",
    ),
    "timing": (
        "a short hold at the peak, then a quicker release",
        "the main action takes two beats, with a clear pause before it",
        "the movement is quick in the middle and held at both ends",
    ),
    "exaggeration": (
        "the pose is pushed a little past the natural line",
        "the reach is slightly wider than a realistic one",
        "the final pose holds a touch longer than natural",
    ),
}

# At most two phrases per shot. A sharp gesture needs preparation and a settle;
# walking needs a curved path and a supporting detail.
ACTION_PRINCIPLES: Final[dict[str, tuple[str, str]]] = {
    "sharp_gesture": ("anticipation", "follow_through"),
    "walk": ("arc", "secondary_action"),
}

FORBIDDEN: Final[tuple[str, ...]] = (
    "angry",
    "flirt",
    "sly",
    "sad",
    "emotion",
    "anticipation",
    "squash",
    "stretch",
    "follow through",
    "slow in",
    "slow out",
    "secondary action",
    "exaggeration",
)


def enabled(env: dict[str, str] | None = None) -> bool:
    value = (env if env is not None else os.environ).get(ENV, "0").strip().lower()
    return value in ("1", "true", "yes", "on")


def phrases_for(action: str | None) -> tuple[str, ...]:
    """First (deterministic) phrasing of the two principles for an action."""
    names = ACTION_PRINCIPLES.get(action or "")
    if not names:
        return ()
    return tuple(PHRASES[name][0] for name in names)[:2]


def apply(prompt: str, action: str | None, *, enabled_override: bool | None = None) -> str:
    """Append at most two observable phrases; disabled/unknown returns unchanged.

    `enabled_override` lets the API preset opt in without an environment change.
    """
    if enabled_override is None:
        enabled_override = enabled()
    if not enabled_override:
        return prompt
    additions = [phrase for phrase in phrases_for(action) if phrase not in prompt]
    if not additions:
        return prompt
    return prompt.rstrip() + " " + " ".join(additions[:2])
