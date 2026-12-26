"""WP-DIRECTION-AND-DEPTH-01, part 1b: reference asset hints."""

from __future__ import annotations

from app.asset_requirements import suggest_assets


def test_corridor_plan_marks_existing_character_and_missing_set() -> None:
    plan = {
        "references": [
            {"role": "character", "alias": "Виктория"},
            {"role": "character", "alias": "Борис"},
            {"role": "location", "alias": "коридор"},
            {"role": "prop", "alias": "ключ"},
        ]
    }
    existing = [{"role": "character", "name": "Виктория"}]
    needs = suggest_assets("Коридор", plan, existing)
    assert [(n.role, n.name, n.has_reference) for n in needs] == [
        ("character", "Виктория", True),
        ("character", "Борис", False),
        ("location", "коридор", False),
        ("prop", "ключ", False),
    ]


def test_milk_apocalypse_includes_style_and_props() -> None:
    plan = {
        "references": [
            {"role": "character", "alias": "Максим"},
            {"role": "location", "alias": "кухня"},
            {"role": "prop", "alias": "кофейная чашка"},
            {"role": "style", "alias": "milk-white palette"},
        ]
    }
    existing = [
        {"role": "character", "name": "Максим"},
        {"role": "location", "name": "кухня"},
    ]
    needs = suggest_assets("Milk Apocalypse", plan, existing)
    assert [n.role for n in needs] == ["character", "location", "prop", "style"]
    assert needs[0].has_reference and needs[1].has_reference
    assert not needs[2].has_reference and not needs[3].has_reference


def test_plan_without_refs_falls_back_to_scene_level_hints() -> None:
    needs = suggest_assets("Коридор", {"references": []})
    assert [(n.role, n.name) for n in needs] == [
        ("character", "Коридор"),
        ("location", "Коридор"),
    ]
    assert all(not n.has_reference for n in needs)
