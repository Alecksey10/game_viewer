"""Геометрия портретов верхней панели: 10 слотов, 5 Radiant и 5 Dire.

Доли сняты со снимков 1280x720; пересчёт под другой размер — умножение на высоту
кадра, поэтому UI-масштаб 1080p/1440p не требует правок. Точные `x` дают полоски
цветов, если сервис `bar_colors` их нашёл; без полосок слоты считаются по долям.
"""
from __future__ import annotations

from typing import Any, Mapping

PORTRAIT_WIDTH = 0.0542  # ширина портрета от высоты кадра: 39 px при 720
PORTRAIT_ASPECT = 9 / 16  # высота = ширина * 9/16: 22 px при 39
TOP = 0.0056  # под полоской цвета: 4 px при 720
GAP = 0.0042  # зазор между портретами: 3 px при 720
LEFT_START = 0.2836  # левый край первого портрета Radiant: 363 px при 1280
RIGHT_START = 0.5563  # левый край первого портрета Dire: 712 px при 1280
TEAMS = ("radiant", "dire")


def slots(
    width: int, height: int, bars: list[Mapping[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Квадраты 10 портретов по порядку: слот 1–5 Radiant, 6–10 Dire."""
    tile_w = max(6, round(height * PORTRAIT_WIDTH))
    top = round(height * TOP)
    gap = max(1, round(height * GAP))
    starts = (round(width * LEFT_START), round(width * RIGHT_START))
    found = len(bars or ())
    result: list[dict[str, Any]] = []
    for index in range(10):
        team, column = divmod(index, 5)
        bar = bars[index] if bars is not None and index < found else None
        # Ширина полоски бывает уже портрета (соседние полоски сливаются),
        # поэтому берём её, только если она рядом с ожидаемой.
        detected = int(bar["width"]) if bar is not None else 0
        slot_w = detected if 0.6 * tile_w <= detected <= 1.3 * tile_w else tile_w
        result.append(
            {
                "slot": index + 1,
                "side": TEAMS[team],
                "left": int(bar["x"]) if bar is not None else starts[team] + column * (tile_w + gap),
                "top": top,
                "width": max(6, slot_w),
                "height": max(4, round(slot_w * PORTRAIT_ASPECT)),
                "color": str(bar.get("color") or "") if bar is not None else "",
            }
        )
    return result
