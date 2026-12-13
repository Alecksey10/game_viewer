"""`heroes` — герои по снимку экрана: заглушка AI-сервиса.

Выход `{heroes, confidence}`; порог и отказ — `requirements/modules.md` § 6.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes

from .service import HeroRecognitionService

services = {"hero_recognition": HeroRecognitionService()}


async def run(inbox, ctx) -> None:
    refreshed = -1
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("screen")
        if source is None:
            continue
        heroes, confidence = ctx.service("hero_recognition").recognize(
            source.value["image"]
        )
        if confidence < 0.5 or not heroes:
            if source.version != refreshed:
                refreshed = source.version
                ctx.refresh("screen")
            continue
        ctx.publish({"heroes": heroes, "confidence": confidence})


module = define(
    Contract(
        id="heroes",
        kind="computed",
        version=1,
        needs=("screen 1..1",),
        output=shapes.object_(
            heroes=shapes.array_(shapes.string()), confidence=shapes.number()
        ),
        ttl=30.0,
        latency="compute",
        uses=("hero_recognition",),
    ),
    run,
)
