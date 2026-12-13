"""`hero_players` — герой ↔ игрок: сессионные данные, один раз за сессию.

Выход `{players: {герой: игрок}}`, TTL `session`; — `requirements/modules.md` § 6.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes

from .service import PlayerRecognitionService

services = {"player_recognition": PlayerRecognitionService()}


async def run(inbox, ctx) -> None:
    published = False
    refreshed = -1
    async for event in inbox:
        if event.kind is EventKind.EXPIRE or published:
            continue
        source = ctx.get("screen")
        if source is None:
            continue
        players = ctx.service("player_recognition").recognize(source.value["image"])
        if not players:
            if source.version != refreshed:
                refreshed = source.version
                ctx.refresh("screen")
            continue
        ctx.publish({"players": players})
        published = True


module = define(
    Contract(
        id="hero_players",
        kind="computed",
        version=1,
        needs=("screen 1..1",),
        output=shapes.object_(players=shapes.map_(shapes.string())),
        ttl="session",
        latency="compute",
        uses=("player_recognition",),
    ),
    run,
)
