"""`hero_off_lane` — герой пропал с миникарты дольше `OFF_LANE_SECONDS`.

Выход `{heroes, window}`; окно, время и «неизвестно ≠ нет» —
`requirements/modules.md` § 5.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes

OFF_LANE_SECONDS = 4.0


async def run(inbox, ctx) -> None:
    last_seen: dict[str, float] = {}
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("hero_positions")
        if source is None:
            continue
        now = ctx.now()
        present: set[str] = set()
        for item in source.value["positions"]:
            hero = item["hero"]
            present.add(hero)
            last_seen[hero] = now
        off_lane = sorted(
            hero
            for hero, at in last_seen.items()
            if hero not in present and now - at >= OFF_LANE_SECONDS
        )
        ctx.publish({"heroes": off_lane, "window": OFF_LANE_SECONDS})


module = define(
    Contract(
        id="hero_off_lane",
        kind="computed",
        version=1,
        needs=("hero_positions 1..1",),
        output=shapes.object_(
            heroes=shapes.array_(shapes.string()), window=shapes.number()
        ),
        ttl=10.0,
        latency="fast",
    ),
    run,
)
