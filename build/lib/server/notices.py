"""Правила уведомлений сервера: значение модуля → `Notice`.

Политика, а не ядро: ядро публикует значения, решение «это уведомление» живёт
здесь. Правила расширений подключаются их же файлами (`notices`), поэтому новый
модуль не требует правки этого файла. Формат — `requirements/client_ui.md` § 1–2.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping

from core import Notice

Rule = Callable[[Any], Notice | None]


def gank_window(value: Any) -> Notice | None:
    if not isinstance(value, Mapping) or not value.get("open"):
        return None
    return Notice("warning", "gank_window", f"возможен ганк: {value['minute']}-я минута")


def gank(value: Any) -> Notice | None:
    if not isinstance(value, Mapping) or not value.get("open"):
        return None
    heroes = ", ".join(value.get("heroes") or [])
    return Notice("alert", "gank", f"возможен ганк: {heroes}") if heroes else None


def rune_timer(value: Any) -> Notice | None:
    if not isinstance(value, Mapping) or not value.get("open"):
        return None
    return Notice("info", "rune_timer", f"скоро руна: через {int(value['seconds_left'])} с")


CORE_RULES: dict[str, Rule] = {
    "gank_window": gank_window,
    "gank": gank,
    "rune_timer": rune_timer,
}


def build_rules(extras: Iterable[Any] = ()) -> dict[str, Rule]:
    """Правила ядра плюс правила расширений: расширение приносит свои `notices`."""
    rules = dict(CORE_RULES)
    for file in extras:
        rules.update(getattr(file, "notices", {}))
    return rules
