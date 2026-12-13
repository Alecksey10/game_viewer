"""Правила уведомлений сервера: значение модуля → `Notice`.

Политика, а не ядро: ядро публикует значения, решение «это уведомление» живёт
в модулях. Каждый модуль объявляет своё правило атрибутом `notices`, а этот
файл только собирает их вместе. Формат — `requirements/client_ui.md` § 1–2,
размещение правил — `requirements/module_system.md` § 3.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from core import Notice

Rule = Callable[[Any], Notice | None]


def build_rules(extras: Iterable[Any] = ()) -> dict[str, Rule]:
    """Правила всех модулей ядра плюс правила расширений.

    `MODULES` читаются всегда; `extras` добавляют свои `notices` (расширения).
    """
    import modules as package

    rules: dict[str, Rule] = {}
    for file in (*package.MODULES, *extras):
        rules.update(getattr(file, "notices", {}) or {})
    return rules
