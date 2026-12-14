"""Сервис `bar_colors`: цвета героев по полоскам верхней панели снимка.

Палитра и пороги принадлежат модулю `player_colors`. Сервисом пользуются
`player_colors` и расширение `hero_guess` через `ctx.service("bar_colors")`,
поэтому класс лежит здесь, а регистрация идёт в `build_services`.
Документация — `requirements/module_system.md` § 4, `requirements/modules.md` § 4.
"""
from __future__ import annotations

import io
from collections.abc import Mapping
from typing import Any

# Цвета игроков Dota: полоски над портретами верхней панели, снятые со снимков
# `static/`. Порядок не важен, важен ближайший цвет по RGB.
BAR_PALETTE = {
    "blue": (52, 120, 255),
    "teal": (105, 255, 191),
    "purple": (190, 0, 188),
    "yellow": (252, 247, 25),
    "orange": (252, 103, 1),
    "pink": (249, 134, 193),
    "olive": (159, 180, 75),
    "cyan": (96, 211, 238),
    "green": (2, 134, 35),
    "brown": (168, 109, 9),
}
BAR_CONTRAST = 60
BAR_BRIGHTNESS = 110
BAR_DISTANCE = 90.0


def nearest_bar_color(rgb: tuple[int, int, int]) -> str | None:
    """Имя цвета палитры, ближайшее к RGB; слишком далёкое — «неизвестно»."""
    best_name: str | None = None
    best_distance: float | None = None
    for name, reference in BAR_PALETTE.items():
        distance = sum((value - ref) ** 2 for value, ref in zip(rgb, reference)) ** 0.5
        if best_distance is None or distance < best_distance:
            best_name, best_distance = name, distance
    if best_distance is None or best_distance > BAR_DISTANCE:
        return None
    return best_name


class BarColorService:
    """Цвета героев по верхней панели снимка: полоски цвета игрока над портретами.

    Полоска — насыщенная строка пикселей у самой кромки кадра, шириной с портрет.
    Цвет берётся по верхней строке полоски: ниже начинается сам портрет, и его
    краски к цвету игрока отношения не имеют. Пустой список — «не распознано»,
    а не «героев нет»: модуль просит свежий снимок.
    """

    def read(
        self, image: bytes, region: Mapping[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """Цвета полосок. Без `region` полоска ищется сама по верхней части кадра.

        Полоска — самая верхняя строка с наибольшим числом цветных отрезков.
        Так находится и кадр 16:9, и кадр 16:10 с полями, и другой HUD Scale.
        """
        from PIL import Image

        base = Image.open(io.BytesIO(image)).convert("RGB")
        if region is None:
            return self._auto_read(base)
        return self._read_region(base, region)

    def _auto_read(self, base) -> list[dict[str, Any]]:
        """Полоска — самая верхняя строка с цветными отрезками.

        Берём первые три непустые строки и оставляем самую богатую: верхняя
        строка может обрезать полоску, но не должна уступить портретам ниже.
        """
        width, height = base.size
        band_height = max(2, int(height * 0.006))
        step = max(1, int(height * 0.005))
        found: list[list[dict[str, Any]]] = []
        for top in range(0, max(1, int(height * 0.10)), step):
            colors = self._read_region(
                base,
                {
                    "left": int(width * 0.25),
                    "top": top,
                    "width": max(16, int(width * 0.50)),
                    "height": band_height,
                },
            )
            if colors:
                found.append(colors)
                if len(found) >= 3:
                    break
        return max(found, key=len) if found else []

    def _read_region(self, base, region: Mapping[str, Any]) -> list[dict[str, Any]]:
        left, top = int(region["left"]), int(region["top"])
        band_width, band_height = int(region["width"]), int(region["height"])
        band = base.crop((left, top, left + band_width, top + band_height))
        flatten = getattr(band, "get_flattened_data", None)
        pixels = list(flatten() if flatten is not None else band.getdata())
        mask = [
            [
                max(px) - min(px) > BAR_CONTRAST and max(px) > BAR_BRIGHTNESS
                for px in pixels[row * band_width : (row + 1) * band_width]
            ]
            for row in range(band_height)
        ]
        hits = [
            sum(1 for row in range(band_height) if mask[row][x])
            for x in range(band_width)
        ]
        min_width = max(8, int(band_width * 0.02))
        max_width = int(band_width * 0.14)
        colors: list[dict[str, Any]] = []
        start: int | None = None
        for x in range(band_width + 1):
            filled = x < band_width and hits[x] >= 2
            if filled and start is None:
                start = x
                continue
            if filled or start is None:
                continue
            span = x - start
            if min_width <= span <= max_width:
                strip = self._strip(pixels, mask, band_width, band_height, start, x - 1)
                if strip is not None:
                    colors.append({"color": strip, "x": left + start, "width": span})
            start = None
        return colors

    @staticmethod
    def _strip(
        pixels: list[tuple[int, int, int]],
        mask: list[list[bool]],
        band_width: int,
        band_height: int,
        x0: int,
        x1: int,
    ) -> str | None:
        row = next((y for y in range(band_height) if any(mask[y][x0 : x1 + 1])), None)
        if row is None:
            return None
        samples = [
            pixels[row * band_width + x] for x in range(x0, x1 + 1) if mask[row][x]
        ]
        if not samples:
            return None
        median = tuple(
            sorted(sample[channel] for sample in samples)[len(samples) // 2]
            for channel in range(3)
        )
        return nearest_bar_color(median)
