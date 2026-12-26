"""WP-DIRECTION-AND-DEPTH-01, part 1a: observable performance directions."""

from __future__ import annotations

from app import performance_direction as pd


def test_known_intent_has_phases_and_tags() -> None:
    result = pd.direct("Виктория", "suppressed anger", "she wants him to leave", "Уходи.", 3.0)
    assert result.ltx_performance.startswith("Before speaking, Виктория")
    assert "after the line" in result.ltx_performance
    assert result.tts_tags == ["[quietly]", "[firmly]"]
    assert result.warnings == []


def test_no_emotion_or_principle_words_in_ltx() -> None:
    for intent in list(pd.INTENTS) + ["unknown intent"]:
        text = pd.direct("A", intent, "hidden", "line", 3.0).ltx_performance.lower()
        for forbidden in pd.FORBIDDEN:
            assert forbidden not in text, (intent, forbidden)


def test_long_line_and_many_actions_warn() -> None:
    result = pd.direct("A", "tired", line="hello", duration_s=4.5, action_count=2)
    assert "line_or_shot_longer_than_4s" in result.warnings
    assert "more_than_one_action" in result.warnings


def test_empty_line_warns_and_default_is_deterministic() -> None:
    a = pd.direct("A", "no mapping", "", "", 2.0)
    b = pd.direct("A", "no mapping", "", "", 2.0)
    assert a == b
    assert "empty_line" in a.warnings
    assert a.tts_tags == ["[quietly]"]


def test_female_character_uses_female_pronouns() -> None:
    result = pd.direct("Виктория", "firm", line="Уходи.", pronoun="she")
    text = result.ltx_performance
    assert " her " in text or "her " in text
    assert " she " in text or "she " in text
    assert " his " not in text
    assert " he " not in text
    assert "they" not in text


def test_default_pronoun_is_they() -> None:
    text = pd.direct("A", "firm", line="x").ltx_performance
    assert " they " in text or "they " in text
    assert " his " not in text


def test_forbidden_is_checked_on_final_string(monkeypatch) -> None:
    monkeypatch.setitem(pd.INTENTS, "anger", ("angry jaw", "{subj} speak{es}", "{subj} stop{s}"))
    try:
        pd.direct("A", "anger", line="x")
    except ValueError as exc:
        assert "forbidden" in str(exc)
    else:
        raise AssertionError("FORBIDDEN was not applied")


def test_intents_are_substrings_case_insensitive() -> None:
    assert "[quietly]" in pd.direct("A", "TIRED", line="x").tts_tags
    assert "[firmly]" in pd.direct("A", "be firm", line="x").tts_tags
