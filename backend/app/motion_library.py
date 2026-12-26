"""Библиотека готовых движений (DECISIONS §4.39): кто в кадре → какой набор взять.

В git лежит только каталог (`motion_catalog.json`): кто, что делает, лицензия, ссылка.
Сами файлы — на Маке в `runtime/assets_ext/<folder>` и в репозиторий не попадают. В каталоге
только бесплатные наборы с открытой или свободной лицензией.

Правило подбора: чужое движение не подставляется. Нет кошки — так и говорим, а не даём собаку.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

CATALOG = Path(__file__).with_name("motion_catalog.json")
Group = Literal["human", "animal", "bird"]

# Вид → группа и слова промта. Порядок важен только для чтения: ищутся все виды.
_SPECIES: dict[str, tuple[Group, str, str]] = {
    "human": ("human", "человек", (
        r"человек\w*|люд(?:и|ей|ям|ьми|ях)|мужчин\w*|мужик\w*|женщин\w*|девушк\w*|девочк\w*|мальчик\w*"
        r"|парень|парн(?:я|ю|ем|и|ей)|старик\w*|старух\w*|бабушк\w*|дедушк\w*|ребён\w*|ребенок|дет(?:и|ей|ям)"
        r"|man|men|woman|women|person|people|boys?|girls?|guys?|child|children|lady|gentleman"
    )),
    "cat": ("animal", "кошка", (
        r"кот(?:а|у|ом|е|ы|ов|ам|ами|ах|ик\w*|ята|ят|ятам|ёнок|енок|ёнка|енка)?|кошк\w*|кошек|кошеч\w*"
        r"|cats?|kittens?|kitty"
    )),
    "dog": ("animal", "собака", r"собак\w*|собач\w*|п[её]с|пса|псу|псом|псы|псов|щен\w*|мопс\w*|dogs?|pupp(?:y|ies)|pugs?"),
    "wolf": ("animal", "волк", r"волк(?:а|у|ом|и|ов|ам|ами)?|волчиц\w*|wolf|wolves"),
    "horse": ("animal", "лошадь", r"лошад\w*|кон(?:ь|я|ю|ём|ем|и|ей)|horses?"),
    "cow": ("animal", "корова", r"коров(?:а|ы|у|е|ой|ам|ами)?|cows?"),
    "sheep": ("animal", "овца", r"овц\w*|овец|sheep"),
    "pig": ("animal", "свинья", r"свинь\w*|свиней|порос\w*|pigs?|piglets?"),
    "llama": ("animal", "лама", r"лам(?:а|ы|у|е|ой)|llamas?"),
    "bird": ("bird", "птица", r"птиц\w*|птич\w*|birds?"),
    "pigeon": ("bird", "голубь", r"голуб(?:ь|я|ю|ем|и|ей|ям|ями)|pigeons?|doves?"),
    "eagle": ("bird", "орёл", r"ор[её]л|орл(?:а|у|ом|ы|ов)|eagles?"),
    "parrot": ("bird", "попугай", r"попуга\w*|parrots?|budgies?|budgerigars?"),
    "crow": ("bird", "ворона", r"ворон(?:а|ы|у|е|ой|ов|ам)?|crows?|ravens?"),
    "chicken": ("bird", "курица", r"куриц\w*|кур(?:ы|ам)|петух\w*|chickens?|roosters?|hens?"),
}
# Составные действия раньше простых: «садится» не должно стать «сидит».
_ACTIONS: dict[str, tuple[str, str]] = {
    "sit_down": ("садится", r"садит(?:ся|есь)|усаживает\w*|присажива\w*|sits? down|sitting down"),
    "stand_up": ("встаёт", r"вста[её]т|поднимается со стула|stands? up|standing up|gets? up"),
    "pick_up": ("берёт", r"бер[её]т|подбирает|подхватывает|picks? up|picking up|grabs?|grabbing"),
    "sneak": ("крадётся", r"крад[её]т(?:ся)|подкрадыва\w*|sneaks?|sneaking|creeps?|creeping"),
    "walk": ("идёт", r"ид[её]т|идут|ходит|ходят|шага\w*|подходит|проходит|прогулива\w*|walks?|walking|strolls?|strolling"),
    "run": ("бежит", r"беж(?:ит|ат)|бега(?:ет|ют)|runs?|running|jogs?|jogging|sprints?|sprinting"),
    "crouch": ("сидит на корточках", r"на корточках|приседа\w*|crouch(?:es|ing)?|squats?|squatting"),
    "sit": ("сидит", r"сид(?:ит|ят)|sits?|sitting"),
    "dance": ("танцует", r"танцу\w*|пляш\w*|dances?|dancing"),
    "push": ("толкает", r"толка\w*|push(?:es|ing)?"),
    "punch": ("бьёт", r"бь[её]т кулаком|дер[её]тся|punch(?:es|ing)?"),
    "jump": ("прыгает", r"прыга\w*|jumps?|jumping|leaps?|leaping"),
    "fly": ("летит", r"лет(?:ит|ят|ает|ают)|взлета\w*|fl(?:y|ies|ying)|soars?|soaring"),
    "swim": ("плывёт", r"плыв[её]т|плыв\w*|плава\w*|swims?|swimming"),
    "fall": ("падает", r"пада(?:ет|ют)|falls?|falling|collapses?"),
    "talk": ("говорит", r"говор\w*|разговарива\w*|рассказыва\w*|talks?|talking|speaks?|speaking|says"),
    "idle": ("стоит", r"сто(?:ит|ят)|stands?|standing"),
}


def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", re.IGNORECASE)


_SPECIES_RE = {name: _compiled(pattern) for name, (_, _, pattern) in _SPECIES.items()}
_ACTIONS_RE = {name: _compiled(pattern) for name, (_, pattern) in _ACTIONS.items()}
# Действие относится к ближайшему герою своей части фразы.
_CLAUSE = re.compile(r"[.,;:!?\n]+|(?<!\w)(?:и|а|пока|while|and|as)(?!\w)", re.IGNORECASE)
_QUOTED = re.compile(r"\"[^\"]*\"|«[^»]*»|“[^”]*”")


class MotionError(RuntimeError):
    """Движение из каталога нельзя взять: нет такого или файл не скачан."""


@dataclass
class Subject:
    species: str
    actions: list[str] = field(default_factory=list)

    @property
    def group(self) -> Group:
        return _SPECIES[self.species][0]

    @property
    def title(self) -> str:
        return _SPECIES[self.species][1]


def detect(prompt: str) -> list[Subject]:
    """Кто в кадре и что делает. Реплики в кавычках не смотрим: там говорят, а не делают."""

    found: dict[str, Subject] = {}
    last: list[Subject] = []
    for clause in _CLAUSE.split(_QUOTED.sub(" ", prompt)):
        names = [name for name, pattern in _SPECIES_RE.items() if pattern.search(clause)]
        if any(_SPECIES[name][0] == "bird" for name in names if name != "bird"):
            names = [name for name in names if name != "bird"]
        if names:
            last = [found.setdefault(name, Subject(name)) for name in names]
        rest = clause
        for action, pattern in _ACTIONS_RE.items():
            if not pattern.search(rest):
                continue
            rest = pattern.sub(" ", rest)
            for subject in last:
                if action not in subject.actions:
                    subject.actions.append(action)
    for subject in found.values():
        if {"sit", "talk"} <= set(subject.actions):
            subject.actions.insert(0, "sit_talk")
    return list(found.values())


def species_info(species: str) -> tuple[Group, str]:
    group, title, _ = _SPECIES[species]
    return group, title


@lru_cache(maxsize=1)
def sources() -> tuple[dict[str, Any], ...]:
    return tuple(json.loads(CATALOG.read_text("utf-8"))["sources"])


def _model(source: dict[str, Any], clip: dict[str, Any]) -> dict[str, Any]:
    """Файл и скелет движения: у набора людей он один, у зверей свой на каждый вид."""

    return source["models"][clip["species"]] if "species" in clip else source


def _species(source: dict[str, Any], clip: dict[str, Any]) -> str:
    return clip.get("species") or source["species"][0]


def _ready_clips(source: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    """Движения, которые можно брать: описаны в каталоге, и файл лежит на Маке."""

    return [clip for clip in source["clips"] if (root / source["folder"] / _model(source, clip)["file"]).is_file()]


def installed(source: dict[str, Any], root: Path) -> bool:
    return bool(_ready_clips(source, root))


def _clip_id(source: dict[str, Any], clip: dict[str, Any]) -> str:
    return "/".join([source["id"], *([clip["species"]] if "species" in clip else []), clip["name"]])


def resolve(clip_id: str, root: Path) -> dict[str, Any]:
    """Движение каталога для скрипта Blender. Путь берётся только отсюда, не от клиента."""

    for source in sources():
        for clip in source["clips"]:
            if _clip_id(source, clip) != clip_id:
                continue
            if clip not in _ready_clips(source, root):
                raise MotionError(f"набор «{source['title']}» не скачан: {source['url']}")
            model = _model(source, clip)
            return {
                "file": str(root / source["folder"] / model["file"]),
                "objects": model.get("objects"),
                "rig": model["rig"],
                "group": _SPECIES[_species(source, clip)][0],
                "action": clip["name"],
                "loop": bool(clip.get("loop")),
                "travel": bool(clip.get("travel")),
                "source": source["id"],
                "license": source["license"],
            }
    raise MotionError(f"в каталоге нет движения {clip_id}")


def _source_out(source: dict[str, Any], root: Path) -> dict[str, Any]:
    return {
        "id": source["id"],
        "title": source["title"],
        "url": source["url"],
        "license": source["license"],
        "attribution": source["attribution"],
        "species": source["species"],
        "installed": installed(source, root),
        "reference_only": bool(source.get("reference_only")),
        "note": source.get("note"),
    }


def _clip_out(source: dict[str, Any], clip: dict[str, Any]) -> dict[str, Any]:
    species = _species(source, clip)
    group, name, _ = _SPECIES[species]
    return {
        "id": _clip_id(source, clip),
        "title": clip["title"] if species == "human" else f"{name}: {clip['title']}",
        "action": clip["action"], "source": source["id"], "species": species, "group": group,
        # Обычный размер зверя в метрах: холка у четвероногих, длина тела у птиц.
        "size": _model(source, clip).get("size"),
    }


def library(root: Path) -> dict[str, Any]:
    return {
        "sources": [_source_out(source, root) for source in sources()],
        "clips": [
            _clip_out(source, clip)
            for source in sources()
            for clip in _ready_clips(source, root)
        ],
    }


def _is(species: str, subject: Subject) -> bool:
    if subject.species == "bird":  # «птица» без вида: подойдёт любая
        return _SPECIES[species][0] == "bird"
    return species == subject.species


def _match_one(subject: Subject, root: Path) -> dict[str, Any]:
    covering = [source for source in sources() if any(_is(name, subject) for name in source["species"])]
    moving = [source for source in covering if not source.get("reference_only")]
    ready = [
        (source, clip)
        for source in moving
        for clip in _ready_clips(source, root) if _is(_species(source, clip), subject)
    ]
    clips = [
        _clip_out(source, clip)
        for action in subject.actions
        for source, clip in ready if clip["action"] == action
    ]
    known = [_ACTIONS[action][0] for action in subject.actions if action in _ACTIONS]
    doing = ", ".join(known)
    if clips:
        status, message = "found", f"{subject.title}: движение есть"
    elif ready and not subject.actions:
        status, message = "no_action", f"{subject.title}: не понял по промту, что делает; выбери движение сам"
    elif ready:
        status, message = "no_clip", f"{subject.title}: движения «{doing}» в скачанных наборах нет"
    elif moving:
        status = "not_installed"
        message = f"{subject.title}: бесплатный набор есть, но не скачан: {moving[0]['title']}"
    else:
        status, message = "no_source", f"{subject.title}: бесплатного набора движений нет, снимать с видео"
    return {
        "species": subject.species, "group": subject.group, "title": subject.title,
        "actions": subject.actions, "status": status, "message": message, "clips": clips,
        "sources": [_source_out(source, root) for source in covering],
    }


def match(prompt: str, root: Path) -> list[dict[str, Any]]:
    return [_match_one(subject, root) for subject in detect(prompt)]
