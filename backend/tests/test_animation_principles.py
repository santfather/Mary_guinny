"""WP-DIRECTION-AND-DEPTH-01, part 3: observable cartoon phrases."""

from __future__ import annotations

from app import animation_principles as ap


def test_each_principle_has_two_or_three_phrases() -> None:
    assert set(ap.PHRASES) == {
        "anticipation", "squash_stretch", "follow_through", "slow_in_out",
        "arc", "secondary_action", "timing", "exaggeration",
    }
    assert all(2 <= len(items) <= 3 for items in ap.PHRASES.values())


def test_phrases_are_observable_not_labels() -> None:
    for items in ap.PHRASES.values():
        for phrase in items:
            low = phrase.lower()
            for forbidden in ap.FORBIDDEN:
                assert forbidden not in low, (phrase, forbidden)


def test_disabled_and_unknown_leave_prompt_unchanged() -> None:
    prompt = "Flat 2D cartoon. He raises one hand."
    assert ap.apply(prompt, "sharp_gesture", enabled_override=False) == prompt
    assert ap.apply(prompt, None, enabled_override=True) == prompt
    assert ap.apply(prompt, "unknown", enabled_override=True) == prompt


def test_sharp_gesture_adds_two_phrases() -> None:
    prompt = "Flat 2D cartoon. He raises one hand."
    result = ap.apply(prompt, "sharp_gesture", enabled_override=True)
    assert result.startswith(prompt)
    added = result[len(prompt):].strip()
    assert added.count(".") == 0
    assert added.count("a brief small wind-up") == 1
    assert "ears and coat tails" in added
    assert len(ap.phrases_for("sharp_gesture")) == 2


def test_walk_uses_arc_and_secondary_action() -> None:
    result = ap.apply("He walks.", "walk", enabled_override=True)
    assert "curved path" in result
    assert "one hand stays on the strap" in result
    assert result == ap.apply("He walks.", "walk", enabled_override=True)


def test_environment_flag() -> None:
    assert ap.enabled({"MARY_CARTOON_PRINCIPLES": "1"})
    assert not ap.enabled({"MARY_CARTOON_PRINCIPLES": "0"})
    assert not ap.enabled({})
