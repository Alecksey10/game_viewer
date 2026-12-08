"""`probe_chain` — тестовый вывод: накопление уникальных тиков.

Читает `probe_echo` и отдаёт промежуточный счётчик дальше: `requirements/modules.md` § 10.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes


async def run(inbox, ctx) -> None:
    ticks = 0
    last = ""
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("probe_echo")
        if source is None:
            continue
        echo = str(source.value["echo"])
        if echo != last:
            ticks += 1
            last = echo
        ctx.publish({"ticks": ticks, "last": echo})


module = define(
    Contract(
        id="probe_chain",
        kind="computed",
        version=1,
        needs=("probe_echo 1..1",),
        output=shapes.object_(ticks=shapes.integer(), last=shapes.string()),
        ttl=10.0,
        latency="fast",
    ),
    run,
)
