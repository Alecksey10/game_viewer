"""`clock` — игровое время с часов HUD периодического снимка.

Выход `{clock, minutes, seconds}`; регион, OCR и отказ — `requirements/modules.md` § 3.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes

from .service import OcrService

services = {"ocr": OcrService()}

# Доли кадра: цифры часов в верхней панели HUD (сняты со снимков `static/`).
CLOCK_LEFT = 0.487
CLOCK_RIGHT = 0.511
CLOCK_TOP = 0.019
CLOCK_BOTTOM = 0.036


def region_for(width: int, height: int) -> dict[str, int]:
    """Область цифр часов под размер кадра, а не под фиксированные 1280x720."""
    return {
        "left": int(width * CLOCK_LEFT),
        "top": int(height * CLOCK_TOP),
        "width": max(8, int(width * (CLOCK_RIGHT - CLOCK_LEFT))),
        "height": max(6, int(height * (CLOCK_BOTTOM - CLOCK_TOP))),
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
        value = ctx.service("ocr").read_hud_clock(source.value["image"], region)
        if value is None:
            if source.version != refreshed:
                refreshed = source.version
                ctx.refresh("screen")
            continue
        ctx.publish(value)


module = define(
    Contract(
        id="clock",
        kind="computed",
        version=3,
        needs=("screen 1..1",),
        output=shapes.object_(
            clock=shapes.string(), minutes=shapes.integer(), seconds=shapes.integer()
        ),
        ttl=5.0,
        latency="compute",
        uses=("ocr",),
    ),
    run,
)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "clock",
    "title": "Время игры",
    "fields": [
        {"key": "clock", "label": "Время"},
        {"key": "minutes", "label": "Минут"},
        {"key": "seconds", "label": "Секунд"},
    ],
}
