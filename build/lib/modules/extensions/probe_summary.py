"""`probe_summary` — тестовый вывод поверх `probe_health`.

Показывает наращивание: новый модуль читает существующий, старые о нём не знают.
`requirements/modules.md` § 10.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes


async def run(inbox, ctx) -> None:
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        health = ctx.get("probe_health")
        if health is None:
            continue
        ctx.publish(
            {
                "ok": bool(health.value["ok"]),
                "text": (
                    f"проверка: {health.value['ticks']} тиков, "
                    f"{health.value['seconds']} с сессии"
                ),
            }
        )


module = define(
    Contract(
        id="probe_summary",
        kind="computed",
        version=1,
        needs=("probe_health 1..1",),
        output=shapes.object_(ok=shapes.boolean(), text=shapes.string()),
        ttl=15.0,
        latency="fast",
    ),
    run,
)
