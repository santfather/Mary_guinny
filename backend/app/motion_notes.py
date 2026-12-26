"""Заметки каталога движений в Obsidian (DECISIONS §4.41).

Правда — `motion_catalog.json`; здесь она отражается в папку заметок, по одной на набор. Обратно
ничего не читается. Набор узнаём по свойству `catalog_id`, поэтому файл можно переименовать.
Программа меняет только свои свойства и таблицу между метками, остальной текст принадлежит человеку.
Заметки не удаляются.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from app import motion_library as library

log = logging.getLogger("uvicorn.error")

START = "%% mary:движения — таблицу обновляет Mary Studio, правки здесь пропадут %%"
END = "%% /mary:движения %%"
REJECTED = "не берём"  # решение человека, программа его не меняет
_GROUPS = {"human": "люди", "animal": "животные", "bird": "птицы"}
_NOTE = re.compile(r"\A---\n(.*?\n)---[ \t]*(?:\n|\Z)(.*)\Z", re.DOTALL)
_ID = re.compile(r"^catalog_id:[ \t]*[\"']?([\w-]+)[\"']?[ \t]*$", re.MULTILINE)


def _status(source: dict[str, Any], root: Path) -> str:
    if library.installed(source, root):
        return "подключён"
    if source.get("reference_only"):
        return "только образец"
    folder = root / source["folder"]
    return "скачан, не подключён" if folder.is_dir() and any(folder.iterdir()) else "не скачан"


def _properties(source: dict[str, Any], root: Path) -> dict[str, Any]:
    kinds = [library.species_info(name) for name in source["species"]]
    props: dict[str, Any] = {
        "group": list(dict.fromkeys(_GROUPS[group] for group, _ in kinds)),
        "species": [title for _, title in kinds],
        "license": source["license"],
        "status": _status(source, root),
        "url": source["url"],
    }
    if source["clips"]:  # пока движения не описаны, эти поля ведёт человек
        props["actions"] = list(dict.fromkeys(clip["title"] for clip in source["clips"]))
        props["clip_count"] = len(source["clips"])
    return props


def _table(source: dict[str, Any]) -> str:
    rows = ["| Кто | Движение | Клип |", "|---|---|---|"]
    for clip in source["clips"]:
        _, who = library.species_info(clip.get("species") or source["species"][0])
        rows.append(f"| {who} | {clip['title']} | `{clip['name']}` |")
    return "\n".join([START, "", *rows, "", END])


def _set(front: str, key: str, value: Any) -> str:
    # Списки пишем столбиком, как сам Obsidian, чтобы не переписывать друг за другом.
    if isinstance(value, list):
        text = f"{key}:\n" + "".join(f"  - {json.dumps(item, ensure_ascii=False)}\n" for item in value)
    elif isinstance(value, date):  # без кавычек: иначе Obsidian считает дату текстом
        text = f"{key}: {value.isoformat()}\n"
    else:
        text = f"{key}: {json.dumps(value, ensure_ascii=False)}\n"
    block = re.compile(rf"^{key}:.*\n(?:[ \t]+.*\n|- .*\n)*", re.MULTILINE)
    return block.sub(lambda _: text, front, count=1) if block.search(front) else front + text


def _render(text: str, source: dict[str, Any], root: Path, today: date) -> str | None:
    """Обновлённый текст заметки или None, если её разметку мы не понимаем."""

    match = _NOTE.match(text)
    if match is None:
        return None
    front, body = match.groups()
    fresh = front
    for key, value in _properties(source, root).items():
        if key == "status" and re.search(rf"^status:[ \t]*[\"']?{REJECTED}[\"']?[ \t]*$", front, re.MULTILINE):
            continue
        fresh = _set(fresh, key, value)
    if source["clips"]:
        head, start, rest = body.partition(START)
        _, end, tail = rest.partition(END)
        if start and not end:  # метку конца стёрли: где кончается таблица, неизвестно
            return None
        body = head + _table(source) + tail if start else f"{body.rstrip()}\n\n## Движения\n\n{_table(source)}\n"
    if (fresh, body) == match.groups():
        return text
    return f"---\n{_set(fresh, 'updated', today)}---\n{body}"


def _new_note(source: dict[str, Any], today: date) -> str:
    credit = f"\n\nУказать автора: {source['attribution']}." if source["attribution"] else ""
    return (
        f"---\ntype: motion-source\nproject: Mary_Guiness\ncreated: {today.isoformat()}\n"
        f"catalog_id: {json.dumps(source['id'])}\ntags:\n  - project/Mary_Guiness\n  - motion\n---\n\n"
        f"# {source['title']}\n\n{source.get('note') or ''}{credit}\n\n[Страница набора]({source['url']})\n"
    )


def _write(path: Path, text: str) -> None:
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".mary-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as file:
            file.write(text)
        os.chmod(name, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def sync(folder: Path, root: Path, today: date | None = None) -> list[str]:
    """Обновляет заметки, возвращает имена изменённых файлов."""

    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError(f"папки заметок нет: {folder}")
    if not root.is_dir():  # другая рабочая копия без наборов: не объявлять всё нескачанным
        raise ValueError(f"папки с наборами нет: {root}")
    day = today or date.today()
    notes: dict[str, Path] = {}
    for path in sorted(folder.glob("*.md")):
        try:
            match = _NOTE.match(path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError) as error:
            log.warning("motion notes: не прочитал %s: %s", path.name, error)
            continue
        found = _ID.search(match.group(1)) if match else None
        if found:
            notes.setdefault(found.group(1), path)
    changed = []
    for source in library.sources():
        path = notes.get(source["id"])
        if path is None:
            path = folder / (re.sub(r'[\\/:*?"<>|#^\[\]]+', " ", source["title"]).strip() + ".md")
            if path.exists():
                log.warning("motion notes: %s уже есть, но без catalog_id %s", path.name, source["id"])
                continue
            old, text = None, _new_note(source, day)
        else:
            old = text = path.read_bytes().decode("utf-8")
        fresh = _render(text, source, root, day)
        if fresh is None:
            log.warning("motion notes: разметку %s не понял, не трогаю", path.name)
        elif fresh != old:
            _write(path, fresh)
            changed.append(path.name)
    return changed


def sync_quietly(folder: Path, root: Path) -> None:
    """Для старта backend: заметки — удобство, их поломка не должна мешать студии."""

    try:
        changed = sync(folder, root)
    except Exception as error:  # noqa: BLE001
        log.warning("motion notes: заметки не обновлены: %s", error)
    else:
        log.info("motion notes: обновлено заметок: %d %s", len(changed), ", ".join(changed))
