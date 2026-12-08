"""`probe_health` — тестовая проверка: тики плюс время сессии из ядра.

Требует `probe_chain` и ядровый `time`, о котором `time` не знает. Уведомление
о результате объявляет сам файл (`notices`): `requirements/modules.md` § 10.
"""
from __future__ import annotations

from typing import Any, Mapping

from core import Contract, EventKind, Notice, define, shapes


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        chain = ctx.get("probe_chain")
        time_value = ctx.get("time")
        if chain is None or time_value is None:
            continue
        ticks = int(chain.value["ticks"])
        ctx.publish(
            {
                "ok": ticks > 0,
                "ticks": ticks,
                "seconds": round(float(time_value.value["now"]), 1),
            }
        )


def notice(value: Any) -> Notice | None:
    if not isinstance(value, Mapping) or not value.get("ticks"):
        return None
    level = "success" if value.get("ok") else "warning"
    return Notice(level, "probe_health", f"проверка: {value['ticks']} тиков связи")


module = define(
    Contract(
        id="probe_health",
        kind="computed",
        version=1,
        needs=("probe_chain 1..1", "time 1..1"),
        output=shapes.object_(
            ok=shapes.boolean(), ticks=shapes.integer(), seconds=shapes.number()
        ),
        ttl=15.0,
        latency="fast",
    ),
    run,
)

notices = {"probe_health": notice}
