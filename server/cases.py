"""Кейсы: какие модули включает каждый — по `docs/MODULES.md` § 10.

`capture` — снимок экрана, время с него и время с поправкой; `screenshot` — то же
плюс цвета героев верхней панели (основной кейс периодических снимков); `clock` —
только время и время с поправкой;
`screen` — только полный снимок; `minimap` — только миникарта; `positions` —
миникарта и позиции героев (цвета героев подтянутся по `needs`); `colors` —
только цвета героев из снимка; `session` — сессионные данные «герой ↔ игрок»;
`gank_window` — ганк по времени; `gank` — «возможен ганк» целиком: цвета героев →
миникарта → позиции → герой не на линии → возможен ганк; `rune` — скоро руна.
"""
from __future__ import annotations

from typing import Iterable, Mapping

CASES: dict[str, frozenset[str]] = {
    "capture": frozenset({"screen", "clock", "game_time"}),
    "screenshot": frozenset({"screen", "clock", "game_time", "player_colors"}),
    "clock": frozenset({"clock", "game_time"}),
    "screen": frozenset({"screen"}),
    "minimap": frozenset({"minimap"}),
    "positions": frozenset({"minimap", "hero_positions"}),
    "colors": frozenset({"hero_colors"}),
    "session": frozenset({"hero_players"}),
    "gank_window": frozenset({"gank_window"}),
    "gank": frozenset(
        {"hero_colors", "minimap", "hero_positions", "hero_off_lane", "gank"}
    ),
    "rune": frozenset({"rune_timer"}),
    "events": frozenset({"match_events"}),
}


def build_cases(extra: Mapping[str, Iterable[str]] | None = None) -> dict[str, frozenset[str]]:
    """Кейсы ядра плюс кейсы расширений: новый кейс не правит этот словарь."""
    cases = dict(CASES)
    for case_id, module_ids in (extra or {}).items():
        cases[case_id] = frozenset(module_ids)
    return cases
