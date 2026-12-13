"""`hero_positions` — позиции героев по цветным точкам миникарты.

Выход `{positions: [{hero, x, y}]}`; цвета, отказ — `requirements/modules.md` § 5.
"""
from __future__ import annotations

from core import Contract, EventKind, Unsatisfied, define, shapes

from .service import PositionRecognitionService

services = {"position_recognition": PositionRecognitionService()}


async def run(inbox, ctx) -> None:
    refreshed = -1
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("minimap")
        colors = ctx.get("hero_colors")
        if source is None or colors is None:
            continue
        detected = ctx.service("position_recognition").recognize(source.value["image"])
        if not detected:
            if source.version != refreshed:
                refreshed = source.version
                ctx.refresh("minimap")
            continue
        names = {color: hero for hero, color in colors.value["colors"].items()}
        positions = [
            {"hero": names[color], "x": int(x), "y": int(y)}
            for color, (x, y) in detected.items()
            if color in names
        ]
        if positions:
            ctx.publish({"positions": positions})


module = define(
    Contract(
        id="hero_positions",
        kind="computed",
        version=1,
        needs=("minimap 1..1", "hero_colors 1..1"),
        output=shapes.object_(
            positions=shapes.array_(
                shapes.object_(hero=shapes.string(), x=shapes.integer(), y=shapes.integer())
            )
        ),
        ttl=5.0,
        latency="compute",
        uses=("position_recognition",),
    ),
    run,
)
