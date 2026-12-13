"""`rune_timer` — скоро руна: до следующей меньше `NOTICE_SECONDS`.

Выход `{open, seconds_left, next_minute}`; период и порог — `requirements/modules.md` § 7.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, Notice, define, shapes


def notice(value: Any) -> Notice | None:
    """Значение `rune_timer` → уведомление: только при `open`."""
    if not isinstance(value, Mapping) or not value.get("open"):
        return None
    return Notice("info", "rune_timer", f"скоро руна: через {int(value['seconds_left'])} с")

RUNES_EVERY = 120.0
NOTICE_SECONDS = 20.0


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        time_value = ctx.get("game_time")
        if time_value is None:
            continue
        now = float(time_value.value["now"])
        next_at = (int(now // RUNES_EVERY) + 1) * RUNES_EVERY
        seconds_left = max(0.0, next_at - now)
        ctx.publish(
            {
                "open": seconds_left <= NOTICE_SECONDS,
                "seconds_left": round(seconds_left, 1),
                "next_minute": int(next_at // 60),
            }
        )


module = define(
    Contract(
        id="rune_timer",
        kind="computed",
        version=2,
        needs=("game_time 1..1",),
        output=shapes.object_(
            open=shapes.boolean(),
            seconds_left=shapes.number(),
            next_minute=shapes.integer(),
        ),
        ttl=2.0,
        latency="fast",
    ),
    run,
)

# Правило уведомления: формат — `requirements/client_ui.md` § 1–2.
notices = {"rune_timer": notice}

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "rune_timer",
    "title": "Руна",
    "fields": [
        {"key": "open", "label": "Скоро", "format": "yes_no"},
        {"key": "seconds_left", "label": "Секунд"},
        {"key": "next_minute", "label": "Минута"},
    ],
}
