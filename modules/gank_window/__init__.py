"""`gank_window` — «ганк возможен» на этой минуте.

Выход `{open, minute}`, публикация только на изменении — `requirements/modules.md` § 7.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, Notice, define, shapes


def notice(value: Any) -> Notice | None:
    """Значение `gank_window` → уведомление: только при `open`."""
    if not isinstance(value, Mapping) or not value.get("open"):
        return None
    return Notice(
        "warning", "gank_window", f"возможен ганк: {value['minute']}-я минута"
    )


async def run(inbox, ctx) -> None:
    last: tuple[bool, int] | None = None
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        time_value = ctx.get("game_time")
        heroes = ctx.get("heroes")
        if time_value is None or heroes is None:
            continue
        minute = int(time_value.value["now"] // 60) + 1
        state = (bool(heroes.value["heroes"]), minute)
        if state == last:
            continue
        last = state
        ctx.publish({"open": state[0], "minute": minute})


module = define(
    Contract(
        id="gank_window",
        kind="computed",
        version=2,
        needs=("game_time 1..1", "heroes 1..1"),
        output=shapes.object_(open=shapes.boolean(), minute=shapes.integer()),
        ttl=70.0,
        latency="fast",
    ),
    run,
)

# Правило уведомления: формат — `requirements/client_ui.md` § 1–2.
notices = {"gank_window": notice}

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "gank_window",
    "title": "Ганк по времени",
    "fields": [
        {"key": "open", "label": "Возможен", "format": "yes_no"},
        {"key": "minute", "label": "Минута"},
    ],
}
