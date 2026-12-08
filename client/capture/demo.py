"""Демо-«экран» без Dota: часы HUD, миникарта и карточки героев в том же `Frame`.

Метки распознавания лежат в tEXt-чанках PNG; регионы — через `region_for`.
Демо-режим и проверка: `requirements/architecture/04_contracts.md` § 8.
"""
from __future__ import annotations

import io
import time
from typing import Any, Mapping, Sequence

from .base import Frame

LABEL_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
)
CLOCK_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf",
)
PALETTE = ("red", "green", "blue", "yellow", "purple")
COLOR_RGB = {
    "red": (214, 69, 65),
    "green": (76, 175, 110),
    "blue": (79, 129, 224),
    "yellow": (226, 197, 84),
    "purple": (156, 93, 196),
}


def _clock_font(size: int):
    """Шрифт цифр часов: встроенный масштабируемый читается OCR лучше жирного.

    `load_default(size=...)` есть с Pillow 10.1; на старом Pillow берём моноширинный.
    """
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        for path in CLOCK_FONTS:
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
        return ImageFont.load_default()


def _label_font(size: int):
    """Шрифт подписей карточек: только для картинки, OCR его не читает."""
    from PIL import ImageFont

    for path in LABEL_FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


class DemoCapture:
    """Синтетический экран: часы справа сверху, миникарта слева сверху, герои внизу."""

    def __init__(
        self,
        clock: str = "12:34",
        heroes: Sequence[str] = ("Axe", "Pudge"),
        colors: Mapping[str, str] | None = None,
        width: int = 1920,
        height: int = 1080,
        missing: Sequence[str] = ("Pudge",),
        missing_after: float | None = 6.0,
    ) -> None:
        self.clock = clock
        self.heroes = tuple(heroes)
        self.colors = (
            dict(colors)
            if colors is not None
            else {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(self.heroes)}
        )
        self.width = width
        self.height = height
        self.missing = tuple(missing)
        self.missing_after = missing_after
        self._started = time.monotonic()

    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def grab(self, region: Mapping[str, Any] | None = None) -> Frame:
        image = self._render()
        if region is None:
            return Frame(image.width, image.height, self._png(image, self._markers()))
        box = (
            int(region["left"]),
            int(region["top"]),
            int(region["left"]) + int(region["width"]),
            int(region["top"]) + int(region["height"]),
        )
        crop = image.crop(box)
        return Frame(crop.width, crop.height, self._png(crop, self._crop_markers(region)))

    def _missing_now(self) -> set[str]:
        if self.missing_after is None:
            return set()
        if time.monotonic() - self._started < self.missing_after:
            return set()
        return set(self.missing)

    def _clock_region(self) -> dict[str, int]:
        from modules.clock import region_for

        return region_for(self.width, self.height)

    def _minimap_region(self) -> dict[str, int]:
        from modules.minimap import region_for

        return region_for(self.width, self.height)

    def _hero_dots(self) -> dict[str, tuple[int, int]]:
        """Точки героев внутри миникарты; пропавшие не рисуются и не отмечаются."""
        region = self._minimap_region()
        size = int(region["width"])
        step = max(24, size // 4)
        missing = self._missing_now()
        dots: dict[str, tuple[int, int]] = {}
        for index, name in enumerate(self.heroes):
            if name in missing or name not in self.colors:
                continue
            dots[name] = (step + (index % 2) * step, step + (index // 2) * step)
        return dots

    def _render(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (self.width, self.height), (18, 18, 24))
        draw = ImageDraw.Draw(image)
        region = self._clock_region()
        left, top = int(region["left"]), int(region["top"])
        width, height = int(region["width"]), int(region["height"])
        draw.rectangle([left, top, left + width - 1, top + height - 1], fill=(0, 0, 0))
        font = _clock_font(max(8, int(height) - 2))
        text_left, text_top, text_right, text_bottom = draw.textbbox(
            (0, 0), self.clock, font=font
        )
        x = left + (width - (text_right - text_left)) // 2 - text_left
        y = top + (height - (text_bottom - text_top)) // 2 - text_top
        draw.text((x, y), self.clock, font=font, fill=(255, 255, 255))
        self._draw_minimap(draw)
        self._draw_heroes(draw)
        return image

    def _draw_minimap(self, draw) -> None:
        region = self._minimap_region()
        left, top = int(region["left"]), int(region["top"])
        width, height = int(region["width"]), int(region["height"])
        draw.rounded_rectangle(
            [left, top, left + width - 1, top + height - 1],
            radius=10,
            fill=(26, 28, 34),
            outline=(90, 96, 110),
            width=2,
        )
        draw.text(
            (left + 10, top + 8), "миникарта", font=_label_font(20), fill=(120, 124, 134)
        )
        for name, (dot_x, dot_y) in self._hero_dots().items():
            color = COLOR_RGB.get(self.colors[name], (200, 200, 200))
            draw.ellipse(
                [left + dot_x - 7, top + dot_y - 7, left + dot_x + 7, top + dot_y + 7],
                fill=color,
                outline=(255, 255, 255),
                width=2,
            )

    def _draw_heroes(self, draw) -> None:
        if not self.heroes:
            return
        card_width, card_height, gap = 220, 96, 24
        total = len(self.heroes) * card_width + (len(self.heroes) - 1) * gap
        left = (self.width - total) // 2
        top = self.height - card_height - 80
        caption = _label_font(26)
        name_font = _label_font(32)
        missing = self._missing_now()
        for index, name in enumerate(self.heroes):
            x = left + index * (card_width + gap)
            color = COLOR_RGB.get(self.colors.get(name, ""), (120, 120, 120))
            draw.rounded_rectangle(
                [x, top, x + card_width, top + card_height],
                radius=12,
                fill=(30, 30, 38),
                outline=color,
                width=4,
            )
            draw.text((x + 18, top + 12), "герой" if name not in missing else "нет на линии", font=caption, fill=color)
            draw.text((x + 18, top + card_height - 42), name, font=name_font, fill=(235, 235, 235))

    def _markers(self) -> dict[str, str]:
        colors = ",".join(
            f"{name}={self.colors[name]}" for name in self.heroes if name in self.colors
        )
        players = ",".join(
            f"{name}=Player {index + 1}" for index, name in enumerate(self.heroes)
        )
        return {
            "colors:": f"{colors};",
            "heroes:": f"{','.join(self.heroes)};0.9;",
            "players:": f"{players};",
        }

    def _crop_markers(self, region: Mapping[str, Any]) -> dict[str, str]:
        minimap = self._minimap_region()
        if any(int(region.get(key, -1)) != int(minimap[key]) for key in ("left", "top", "width", "height")):
            return {}
        positions = "|".join(
            f"{self.colors[name]}={x},{y}" for name, (x, y) in self._hero_dots().items()
        )
        return {"positions:": f"{positions};"}

    def _png(self, image, markers: Mapping[str, str] | None = None) -> bytes:
        buffer = io.BytesIO()
        if markers:
            from PIL import PngImagePlugin

            info = PngImagePlugin.PngInfo()
            for key, text in markers.items():
                info.add_text(key, text)
            image.save(buffer, "PNG", pnginfo=info)
        else:
            image.save(buffer, "PNG")
        return buffer.getvalue()
