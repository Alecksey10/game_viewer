"""`hero_guess` — герои верхней панели: имя, слот 1–10 и сторона сил.

Портрет HUD сравнивается с галереей официальных артов (ближайший сосед по
косинусу, без нейросети). Обучение и данные — `train.py` и `gallery.py`;
устройство, метрики и подключение — `README.md` и `requirements/modules.md` § 11.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, define, shapes

from .service import HeroGuessService

services = {"hero_guess": HeroGuessService()}

# Заголовок верхней панели с полосками цвета игроков: он же якорь слотов.
BAR_LEFT = 0.25
BAR_RIGHT = 0.75
BAR_HEIGHT = 0.006


def bar_region(width: int, height: int) -> dict[str, int]:
    """Полоса цветов над портретами — тот же регион, что у `player_colors`."""
    return {
        "left": int(width * BAR_LEFT),
        "top": 0,
        "width": max(16, int(width * (BAR_RIGHT - BAR_LEFT))),
        "height": max(2, int(height * BAR_HEIGHT)),
    }


async def run(inbox, ctx) -> None:
    refreshed = -1
    service = ctx.service("hero_guess")
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("screen")
        if source is None or not service.ready:
            continue
        width = int(source.value["width"])
        height = int(source.value["height"])
        bars = ctx.service("bar_colors").read(
            source.value["image"], bar_region(width, height)
        )
        heroes = service.read(source.value["image"], width, height, bars)
        known = [item for item in heroes if item["hero"]]
        if not known:
            if source.version != refreshed:
                refreshed = source.version
                ctx.refresh("screen")
            continue
        ctx.publish(
            {
                "heroes": known,
                "unknown": [item["slot"] for item in heroes if not item["hero"]],
                "confidence": round(
                    sum(item["score"] for item in known) / len(known), 3
                ),
            }
        )


module = define(
    Contract(
        id="hero_guess",
        kind="computed",
        version=1,
        needs=("screen 1..1",),
        output=shapes.object_(
            heroes=shapes.array_(
                shapes.object_(
                    hero=shapes.string(),
                    slot=shapes.integer(),
                    side=shapes.string(),
                    color=shapes.string(),
                    score=shapes.number(),
                )
            ),
            unknown=shapes.array_(shapes.integer()),
            confidence=shapes.number(),
        ),
        ttl=30.0,
        latency="compute",
        uses=("hero_guess", "bar_colors"),
    ),
    run,
)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
def _side(value: Any, side: str) -> str:
    if isinstance(value, (list, tuple)):
        items = [
            f"{item.get('slot')}. {item.get('hero')}"
            for item in value
            if isinstance(item, Mapping) and item.get("side") == side
        ]
        return ", ".join(items)
    return ""


CARD_SCHEMA = {
    "module_id": "hero_guess",
    "title": "Герои на верхней панели",
    "fields": [
        {"key": "heroes", "label": "Radiant", "format": "radiant"},
        {"key": "heroes", "label": "Dire", "format": "dire"},
        {"key": "unknown", "label": "Не опознаны", "format": "join_str"},
        {"key": "confidence", "label": "Уверенность"},
    ],
    "formatters": {
        "radiant": lambda value: _side(value, "radiant"),
        "dire": lambda value: _side(value, "dire"),
    },
}
