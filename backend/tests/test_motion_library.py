"""§4.39: подбор движения по промту — свой вид или честное «нет»."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import motion_library as ml


@pytest.fixture
def root(tmp_path: Path) -> Path:
    source = next(item for item in ml.sources() if item["id"] == "quaternius_ual1")
    target = tmp_path / source["folder"] / source["file"]
    target.parent.mkdir(parents=True)
    target.write_bytes(b"glb")
    return tmp_path


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Мужчина медленно идёт к столу", {"human": ["walk"]}),
        ("Кошка сидит на окне, мужчина бежит", {"cat": ["sit"], "human": ["run"]}),
        ("A tabby cat walks across the floor", {"cat": ["walk"]}),
        ("Женщина садится на стул", {"human": ["sit_down"]}),
        ("Голубь летит над площадью", {"pigeon": ["fly"]}),
        ("Девушка сидит и говорит", {"human": ["sit_talk", "sit", "talk"]}),
        # Похожие слова — не звери; реплика в кавычках — не действие.
        ("Котёл, который стоит на плите, и котлета", {}),
        ("Man stands. He says: \"the dog runs\"", {"human": ["idle", "talk"]}),
        ("Туман над рекой", {}),
    ],
)
def test_detect(prompt: str, expected: dict[str, list[str]]) -> None:
    assert {item.species: item.actions for item in ml.detect(prompt)} == expected


def test_human_gets_installed_clip(root: Path) -> None:
    (item,) = ml.match("Мужчина идёт", root)
    assert item["status"] == "found"
    assert item["clips"][0]["id"] == "quaternius_ual1/Walk_Loop"
    motion = ml.resolve(item["clips"][0]["id"], root)
    assert Path(motion["file"]).is_file() and motion["travel"] and motion["license"] == "CC0 1.0"


def test_never_substitutes_another_species(root: Path) -> None:
    (cat,) = ml.match("кошка идёт", root)
    assert (cat["status"], cat["clips"]) == ("not_installed", [])
    assert all("cat" in source["species"] for source in cat["sources"])
    (crow,) = ml.match("ворона летит", root)
    assert (crow["status"], crow["sources"]) == ("no_source", [])
    # Траектории попугаев — образец для сверки, движение из них не взять.
    (parrot,) = ml.match("попугай летит", root)
    assert parrot["status"] == "no_source" and parrot["sources"][0]["reference_only"]
    (bird,) = ml.match("птица летит", root)
    assert bird["status"] == "not_installed"


def _install(root: Path, source_id: str, species: str) -> None:
    source = next(item for item in ml.sources() if item["id"] == source_id)
    target = root / source["folder"] / source["models"][species]["file"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"blend")


def test_animals_get_only_their_own_clips(root: Path) -> None:
    _install(root, "quaternius_animals2", "dog")
    # Собака из того же набора лежит на месте, но кошке её движение не дают.
    (cat,) = ml.match("кошка идёт", root)
    assert (cat["status"], cat["clips"]) == ("not_installed", [])
    _install(root, "quaternius_animals2", "cat")
    (cat,) = ml.match("кошка идёт", root)
    assert [clip["id"] for clip in cat["clips"]] == ["quaternius_animals2/cat/Walking"]
    assert (cat["clips"][0]["title"], cat["clips"][0]["size"]) == ("кошка: идёт", 0.25)
    motion = ml.resolve("quaternius_animals2/cat/Walking", root)
    assert motion["group"] == "animal" and motion["file"].endswith("Cat.blend")
    (running,) = ml.match("кошка бежит", root)
    assert (running["status"], running["clips"]) == ("no_clip", [])
    with pytest.raises(ml.MotionError, match="не скачан"):
        ml.resolve("quaternius_animals2/wolf/Walking", root)


def test_any_bird_fits_unnamed_bird(root: Path) -> None:
    _install(root, "pigeon_mujtaba", "pigeon")
    (bird,) = ml.match("птица летит", root)
    assert [clip["species"] for clip in bird["clips"]] == ["pigeon"]
    (eagle,) = ml.match("орёл летит", root)
    assert (eagle["status"], eagle["clips"]) == ("not_installed", [])


def test_missing_files_and_unknown_clip(tmp_path: Path, root: Path) -> None:
    with pytest.raises(ml.MotionError, match="не скачан"):
        ml.resolve("quaternius_ual1/Walk_Loop", tmp_path / "empty")
    with pytest.raises(ml.MotionError, match="нет движения"):
        ml.resolve("../../etc/passwd", root)
    assert ml.library(tmp_path / "empty")["clips"] == []


def test_catalog_is_free_and_consistent() -> None:
    ids = [source["id"] for source in ml.sources()]
    assert len(ids) == len(set(ids)) and not any("truebones" in item for item in ids)
    for source in ml.sources():
        assert source["license"] and source["url"].startswith("https://")
        assert set(source["species"]) <= set(ml._SPECIES)
        assert set(source.get("models", {})) <= set(source["species"])
        for clip in source["clips"]:
            model = ml._model(source, clip)
            assert model["file"] and model["rig"]
            assert clip["action"] == "sit_talk" or clip["action"] in ml._ACTIONS or clip["action"] == "interact"
