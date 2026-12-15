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


CONFIG_FILE = "data/config.json"
CONFIG_SCHEMA = {
    "runes_every": float,
    "notice_seconds": float,
}
config_defaults = {
    "runes_every": 120.0,
    "notice_seconds": 20.0,
}


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        time_value = ctx.get("game_time")
        if time_value is None:
            continue
        now = float(time_value.value["now"])
        runs_every = ctx.config("runes_every", config_defaults["runes_every"])
        notice_seconds = ctx.config("notice_seconds", config_defaults["notice_seconds"])
        next_at = (int(now // runs_every) + 1) * runs_every
        seconds_left = max(0.0, next_at - now)
        ctx.publish(
            {
                "open": seconds_left <= notice_seconds,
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