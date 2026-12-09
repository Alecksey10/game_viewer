"""`gank` — возможен ганк: кто-то пропал с линии.

Выход `{open, heroes, minute}`; уведомление отправляет сервер —
`requirements/modules.md` § 7, `requirements/client_ui.md` § 2.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        off_lane = ctx.get("hero_off_lane")
        time_value = ctx.get("time")
        if off_lane is None or time_value is None:
            continue
        heroes = list(off_lane.value["heroes"])
        minute = int(time_value.value["now"] // 60) + 1
        ctx.publish({"open": bool(heroes), "heroes": heroes, "minute": minute})


module = define(
    Contract(
        id="gank",
        kind="computed",
        version=1,
        needs=("hero_off_lane 1..1", "time 1..1"),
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
