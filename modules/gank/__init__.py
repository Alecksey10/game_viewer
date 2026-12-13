"""`gank` — возможен ганк: кто-то пропал с линии.

Выход `{open, heroes, minute}`; уведомление отправляет сервер —
`requirements/modules.md` § 7, `requirements/client_ui.md` § 2.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, Notice, define, shapes


def notice(value: Any) -> Notice | None:
    """Значение `gank` → уведомление: только когда кто-то пропал."""
    if not isinstance(value, Mapping) or not value.get("open"):
        return None
    heroes = ", ".join(value.get("heroes") or [])
    return Notice("alert", "gank", f"возможен ганк: {heroes}") if heroes else None


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        off_lane = ctx.get("hero_off_lane")
        time_value = ctx.get("game_time")
        if off_lane is None or time_value is None:
            continue
        heroes = list(off_lane.value["heroes"])
        minute = int(time_value.value["now"] // 60) + 1
        ctx.publish({"open": bool(heroes), "heroes": heroes, "minute": minute})


module = define(
    Contract(
        id="gank",
        kind="computed",
        version=2,
        needs=("hero_off_lane 1..1", "game_time 1..1"),
        output=shapes.object_(
            open=shapes.boolean(),
            heroes=shapes.array_(shapes.string()),
            minute=shapes.integer(),
        ),
        ttl=5.0,
        latency="fast",
    ),
    run,
)

# Правило уведомления: формат — `requirements/client_ui.md` § 1–2.
notices = {"gank": notice}

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "gank",
    "title": "Ганк",
    "fields": [
        {"key": "open", "label": "Возможен", "format": "yes_no"},
        {"key": "heroes", "label": "Герои", "format": "join_str"},
        {"key": "minute", "label": "Минута"},
    ],
}
