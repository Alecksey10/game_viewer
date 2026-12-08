"""Карточки значений: один вид для любого модуля, включая расширения.

Новый модуль не требует правки GUI: знакомые id получают дружелюбные поля,
незнакомые — общую карточку из пары «ключ → значение».
Формат и уровни: `requirements/client_ui.md` § 3.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Callable

Formatter = Callable[[Any], tuple[str, list[dict[str, str]]]]


def _fields(pairs) -> list[dict[str, str]]:
    return [
        {"label": str(label), "value": str(value)}
        for label, value in pairs
        if value is not None and value != ""
    ]


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _yes(value: Any) -> str:
    return "да" if value else "нет"


def _clock(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    return "Время игры", _fields([("Часы", data.get("clock")), ("Минут", data.get("minutes"))])


def _time(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    now = data.get("now")
    seconds = round(float(now), 1) if isinstance(now, (int, float)) else now
    return "Сессия", _fields([("Секунд", seconds)])


def _screen(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    size = f"{data['width']}×{data['height']}" if "width" in data else None
    return "Снимок экрана", _fields([("Размер", size)])


def _player_colors(value: Any) -> tuple[str, list[dict[str, str]]]:
    colors = _mapping(value).get("colors") or []
    names = ", ".join(str(item.get("color")) for item in colors if isinstance(item, Mapping))
    return "Цвета героев", _fields([("Слотов", len(colors)), ("Цвета", names)])


def _hero_colors(value: Any) -> tuple[str, list[dict[str, str]]]:
    colors = _mapping(value).get("colors") or {}
    pairs = colors.items() if isinstance(colors, Mapping) else []
    return "Цвета героев (снимок)", _fields(
        [("Героев", len(colors)), ("Карта", ", ".join(f"{hero}={color}" for hero, color in pairs))]
    )


def _gank(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    heroes = data.get("heroes") or []
    return "Ганк", _fields(
        [
            ("Возможен", _yes(data.get("open"))),
            ("Герои", ", ".join(str(hero) for hero in heroes)),
            ("Минута", data.get("minute")),
        ]
    )


def _gank_window(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    return "Ганк по времени", _fields(
        [("Возможен", _yes(data.get("open"))), ("Минута", data.get("minute"))]
    )


def _rune(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    return "Руна", _fields(
        [
            ("Скоро", _yes(data.get("open"))),
            ("Секунд", data.get("seconds_left")),
            ("Минута", data.get("next_minute")),
        ]
    )


def _hero_guess(value: Any) -> tuple[str, list[dict[str, str]]]:
    data = _mapping(value)
    sides: dict[str, list[str]] = {"radiant": [], "dire": []}
    for item in data.get("heroes") or []:
        if not isinstance(item, Mapping):
            continue
        side = str(item.get("side") or "")
        if side in sides:
            sides[side].append(f"{item.get('slot')}. {item.get('hero')}")
    unknown = data.get("unknown") or []
    return "Герои на верхней панели", _fields(
        [
            ("Radiant", ", ".join(sides["radiant"])),
            ("Dire", ", ".join(sides["dire"])),
            ("Не опознаны", ", ".join(str(slot) for slot in unknown)),
            ("Уверенность", data.get("confidence")),
        ]
    )


FORMATTERS: dict[str, Formatter] = {
    "hero_guess": _hero_guess,
    "clock": _clock,
    "time": _time,
    "screen": _screen,
    "player_colors": _player_colors,
    "hero_colors": _hero_colors,
    "gank": _gank,
    "gank_window": _gank_window,
    "rune_timer": _rune,
}


def _generic(module_id: str, value: Any) -> tuple[str, list[dict[str, str]]]:
    if not isinstance(value, Mapping):
        return module_id, _fields([("Значение", _yes(value) if isinstance(value, bool) else value)])
    pairs = []
    for key, item in value.items():
        if item is None:
            continue
        if isinstance(item, bool):
            pairs.append((key, _yes(item)))
        elif isinstance(item, (str, int, float)):
            pairs.append((key, item))
        else:
            pairs.append((key, json.dumps(item, ensure_ascii=False, default=str)[:120]))
    return module_id, _fields(pairs)


def card(module_id: str, value: Any) -> dict:
    formatter = FORMATTERS.get(module_id)
    title, fields = formatter(value) if formatter is not None else _generic(module_id, value)
    return {"id": module_id, "title": title, "fields": fields}


def build_cards(values: Mapping[str, Any]) -> list[dict]:
    return [card(module_id, value) for module_id, value in values.items()]
