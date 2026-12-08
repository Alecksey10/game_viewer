"""`probe_echo` — тестовый вывод: повтор тика с меткой.

Промежуточные данные для следующего звена цепочки: `requirements/modules.md` § 10.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("probe_tick")
        if source is None:
            continue
        tick = int(source.value["tick"])
        ctx.publish({"tick": tick, "echo": f"tick-{tick}"})


module = define(
    Contract(
        id="probe_echo",
        kind="computed",
        version=1,
        needs=("probe_tick 1..1",),
        output=shapes.object_(tick=shapes.integer(), echo=shapes.string()),
        ttl=5.0,
        latency="fast",
    ),
    run,
)
