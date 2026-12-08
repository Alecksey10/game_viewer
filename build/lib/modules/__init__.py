"""Каталог модулей: один файл — обе половины модуля, плюс расширения.

Ядро и порядок регистрации: `requirements/architecture/04_contracts.md` § 2.
Расширения и тестовые модули: `requirements/architecture/03_extension.md`,
`requirements/modules.md` § 10.

`MODULES` — основная логика. Расширения лежат в `modules/extensions/` и
подключаются только по запросу: ядро о них не знает, их файлы объявляют свои
`needs` на уже существующие модули.
"""
from __future__ import annotations

import os
from typing import Any, Iterable, Mapping

from core import Registry

from . import (
    clock,
    gank,
    gank_window,
    hero_color_notes,
    hero_colors,
    hero_off_lane,
    hero_players,
    hero_positions,
    heroes,
    minimap,
    player_colors,
    rune_timer,
    screen,
    time,
)

MODULES = (
    time,
    screen,
    minimap,
    clock,
    player_colors,
    heroes,
    hero_color_notes,
    hero_colors,
    hero_players,
    hero_positions,
    hero_off_lane,
    gank,
    gank_window,
    rune_timer,
)

EXTENSIONS_ENV = "DOTA_EXTENSIONS"


def extension_files() -> tuple[Any, ...]:
    """Файлы расширений; импорт ленивый, чтобы ядро не зависело от них."""
    from .extensions import FILES

    return tuple(FILES)


def extension_cases() -> dict[str, frozenset[str]]:
    """Кейсы расширений: подключаются к кейсам ядра при сборке."""
    from .extensions import CASES

    return dict(CASES)


def extensions_enabled() -> bool:
    """Включатель расширений: `DOTA_EXTENSIONS=1` на сервере и на клиенте."""
    return os.environ.get(EXTENSIONS_ENV) == "1"


def register_all(registry: Registry, extra: Iterable[Any] = ()) -> None:
    for file in (*MODULES, *extra):
        registry.register(file.module)


def client_tickers(extra: Iterable[Any] = ()) -> list:
    return [file.ticker for file in (*MODULES, *extra) if hasattr(file, "ticker")]


def client_handlers(capture, extra: Iterable[Any] = ()) -> list:
    return [file.Handler(capture) for file in (*MODULES, *extra) if hasattr(file, "Handler")]
