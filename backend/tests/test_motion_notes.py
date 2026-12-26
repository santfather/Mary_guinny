"""§4.41: каталог движений в заметках Obsidian — текст человека остаётся его."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app import motion_library as ml
from app import motion_notes as mn

DAY = date(2026, 1, 2)
LATER = date(2026, 2, 3)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    source = next(item for item in ml.sources() if item["id"] == "quaternius_ual1")
    target = tmp_path / "assets" / source["folder"] / source["file"]
    target.parent.mkdir(parents=True)
    target.write_bytes(b"glb")
    return tmp_path / "assets"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "vault"
    path.mkdir()
    return path


def _note(folder: Path, source_id: str) -> Path:
    (path,) = [item for item in folder.glob("*.md") if f'catalog_id: "{source_id}"' in item.read_text("utf-8")]
    return path


def test_creates_a_note_per_source_and_then_stays_quiet(folder: Path, root: Path) -> None:
    assert len(mn.sync(folder, root, DAY)) == len(ml.sources())
    human = _note(folder, "quaternius_ual1").read_text("utf-8")
    assert 'status: "подключён"' in human and "clip_count: 19" in human and "`Walk_Loop`" in human
    assert 'status: "не скачан"' in _note(folder, "quaternius_farm").read_text("utf-8")
    assert 'status: "только образец"' in _note(folder, "budges355").read_text("utf-8")
    assert mn.sync(folder, root, LATER) == []
    assert not list(folder.glob(".mary-*"))


def test_keeps_human_text_properties_and_file_name(folder: Path, root: Path) -> None:
    mn.sync(folder, root, DAY)
    mine = folder / "Мои люди.md"
    path = _note(folder, "quaternius_ual1").rename(mine)
    text = path.read_text("utf-8").replace("tags:\n", "rating: 5\ntags:\n").replace("clip_count: 19", "clip_count: 3")
    text = text.replace("`Walk_Loop`", "`Old`").replace("# Quaternius", "Моя мысль про $1 и \\1.\n\n# Quaternius")
    mine.write_text(text + "\nХвост заметки.\n", "utf-8")
    assert mn.sync(folder, root, LATER) == ["Мои люди.md"]
    fresh = mine.read_text("utf-8")
    assert "rating: 5\n" in fresh and "Моя мысль про $1 и \\1." in fresh and fresh.endswith("\nХвост заметки.\n")
    assert "clip_count: 19" in fresh and "`Walk_Loop`" in fresh and "`Old`" not in fresh
    assert "created: 2026-01-02\n" in fresh and "updated: 2026-02-03\n" in fresh
    assert "  - project/Mary_Guiness\n  - motion\n" in fresh


def test_human_rejection_wins(folder: Path, root: Path) -> None:
    mn.sync(folder, root, DAY)
    path = _note(folder, "quaternius_ual1")
    path.write_text(path.read_text("utf-8").replace('status: "подключён"', "status: не берём"), "utf-8")
    assert mn.sync(folder, root, LATER) == []


@pytest.mark.parametrize("broken", ["просто текст без свойств", None])
def test_leaves_unclear_notes_alone(folder: Path, root: Path, broken: str | None) -> None:
    mn.sync(folder, root, DAY)
    path = _note(folder, "quaternius_ual1")
    # Либо свойства стёрты совсем, либо пропала метка конца таблицы.
    text = broken or path.read_text("utf-8").replace(mn.END, "").replace("clip_count: 19", "clip_count: 1")
    path.write_text(text, "utf-8")
    assert mn.sync(folder, root, LATER) == []
    assert path.read_text("utf-8") == text


def test_other_notes_are_not_touched(folder: Path, root: Path) -> None:
    other = folder / "Truebones Zoo.md"
    other.write_text('---\nstatus: "не берём"\n---\n\nПлатный.\n', "utf-8")
    (folder / "bad.md").write_bytes(b"\xff\xfe\x00")
    mn.sync(folder, root, DAY)
    assert other.read_text("utf-8") == '---\nstatus: "не берём"\n---\n\nПлатный.\n'
    assert (folder / "bad.md").read_bytes() == b"\xff\xfe\x00"


def test_missing_folders_change_nothing(folder: Path, root: Path, tmp_path: Path) -> None:
    for notes, assets in ((tmp_path / "нет", root), (Path("."), root), (folder, tmp_path / "нет")):
        with pytest.raises(ValueError):
            mn.sync(notes, assets, DAY)
        mn.sync_quietly(notes, assets)  # старт backend это не роняет
    assert list(folder.iterdir()) == []
