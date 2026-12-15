"""`match_events` — модуль игровых событий и состава крипов по знаниям `knowledge.json`.

Выход `{minute, creeps, upcoming}`.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, Notice, define, shapes
from .schedule import get_creeps, get_upcoming

CONFIG_FILE = "data/knowledge.json"
CONFIG_SCHEMA = {
    "creeps": list,
    "events": list,
}
config_defaults = {
    "creeps": [
        {"from_minute": 0, "melee": 3, "ranged": 1, "siege": False},
        {"from_minute": 10, "melee": 4, "ranged": 1, "siege": False},
        {"from_minute": 30, "melee": 5, "ranged": 1, "siege": True},
    ],
    "events": [
        {"id": "rune", "title": "Руна", "interval": 120, "sound": "rune", "level": "info"},
        {"id": "catapult", "title": "Катапульта", "interval": 300, "sound": "catapult", "level": "warning"},
    ],
}


def notices_rule(value: Any) -> list[Notice]:
    if not isinstance(value, Mapping):
        return []
    upcoming = value.get("upcoming", [])
    notices = []
    for ev in upcoming:
        if ev.get("seconds_left", 999) <= 10.0:
            trig = ev["trigger_at"]
            notices.append(
                Notice(
                    level=ev.get("level", "info"),
                    source="match_events",
                    text=f"{ev['title']} через {int(ev['seconds_left'])} с",
                    data={"dedup_key": f"{ev['id']}:{trig}"},
                )
            )
    return notices


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        time_value = ctx.get("game_time")
        if time_value is None:
            continue
        now = float(time_value.value["now"])
        minute = int(now // 60)

        creeps_data = ctx.config("creeps", config_defaults["creeps"])
        events_data = ctx.config("events", config_defaults["events"])
        know = {"creeps": creeps_data, "events": events_data}

        creeps = get_creeps(minute, know)
        upcoming = get_upcoming(now, know, window=60.0)

        ctx.publish(
            {
                "minute": minute,
                "creeps": creeps,
                "upcoming": upcoming,
            }
        )


module = define(
    Contract(
        id="match_events",
        kind="computed",
        version=1,
        needs=("game_time 1..1",),
        output=shapes.object_(
            minute=shapes.integer(),
            creeps=shapes.object_(
                melee=shapes.integer(),
                ranged=shapes.integer(),
                siege=shapes.boolean(),
            ),
            upcoming=shapes.array_(
                shapes.object_(
                    id=shapes.string(),
                    title=shapes.string(),
                    seconds_left=shapes.number(),
                    level=shapes.string(),
                    sound=shapes.string(),
                    trigger_at=shapes.integer(),
                )
            ),
        ),
        ttl=2.0,
        latency="fast",
    ),
    run,
)

notices = {"match_events": notices_rule}

CARD_SCHEMA = {
    "module_id": "match_events",
    "title": "События и крипы",
    "fields": [
        {"key": "minute", "label": "Минута"},
        {"key": "creeps.melee", "label": "Ближних"},
        {"key": "creeps.ranged", "label": "Дальних"},
        {"key": "upcoming", "label": "Ближайшие тайминги", "format": "upcoming"},
    ],
}
