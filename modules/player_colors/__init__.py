"""`player_colors` — цвета героев по полоскам верхней панели снимка.

Выход `{colors: [{color, x, width}]}` без имени героя; палитра и отказ —
`requirements/modules.md` § 4.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, define, shapes

from .service import BarColorService

services = {"bar_colors": BarColorService()}

# Верхняя панель HUD: полоски цветов игроков у самой кромки кадра.
BAR_LEFT = 0.25
BAR_RIGHT = 0.75
BAR_HEIGHT = 0.006


def region_for(width: int, height: int) -> dict[str, int]:
    """Полоса верхней панели под размер кадра, а не под фиксированные 1280x720."""
    return {
        "left": int(width * BAR_LEFT),
        "top": 0,
        "width": max(16, int(width * (BAR_RIGHT - BAR_LEFT))),
        "height": max(2, int(height * BAR_HEIGHT)),
    }


async def run(inbox, ctx) -> None:
    refreshed = -1
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("screen")
        if source is None:
            continue
        region = region_for(source.value["width"], source.value["height"])
        colors = ctx.service("bar_colors").read(source.value["image"], region)
        if not colors:
            if source.version != refreshed:
                refreshed = source.version
                ctx.refresh("screen")
            continue
        ctx.publish({"colors": colors})


module = define(
    Contract(
        id="player_colors",
        kind="computed",
        version=1,
        needs=("screen 1..1",),
        output=shapes.object_(
            colors=shapes.array_(
                shapes.object_(
                    color=shapes.string(), x=shapes.integer(), width=shapes.integer()
                )
            )
        ),
        ttl=30.0,
        latency="compute",
        uses=("bar_colors",),
    ),
    run,
)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
def _colors_count(value: Any) -> str:
    return str(len(value)) if isinstance(value, (list, tuple)) else str(value)


def _colors_names(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item.get("color")) for item in value if isinstance(item, Mapping))
    return ""


CARD_SCHEMA = {
    "module_id": "player_colors",
    "title": "Цвета героев",
    "fields": [
        {"key": "colors", "label": "Слотов", "format": "count"},
        {"key": "colors", "label": "Цвета", "format": "names"},
    ],
    "formatters": {"count": _colors_count, "names": _colors_names},
}
