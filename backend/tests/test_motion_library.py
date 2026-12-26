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
        if source["clips"]:
            assert source["file"] and source["rig"]
        for clip in source["clips"]:
            assert clip["action"] == "sit_talk" or clip["action"] in ml._ACTIONS or clip["action"] == "interact"
