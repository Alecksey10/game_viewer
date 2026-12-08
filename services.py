"""Сервисы процесса: OCR часов HUD, цвета верхней панели и заглушки распознавания.

Документация: `requirements/architecture/04_contracts.md` § 4 (сервисы `uses`),
`requirements/data_nature.md` § 1 (данные — факт из источника).

Модули не импортируют библиотеки: они просят сервис через `ctx.service(name)`.
Поэтому `ddddocr` можно заменить на `pytesseract` или `easyocr`, не трогая
`modules/clock.py`, а разметку цветов — не трогая `modules/player_colors.py`.
"""
from __future__ import annotations

import io
import re
from typing import Any, Mapping

CLOCK_RE = re.compile(r"^\s*(\d{1,2})\s*:\s*(\d{2})\s*$")
DIGITS_RE = re.compile(r"\D+")

# Часы HUD на снимке 1280x720 занимают ~30x12 пикселей: цифры высотой 7 строк.
# OCR читает их только после увеличения, а путаницу букв с цифрами снимает
# таблица замен: ddddocr часто отдаёт «l0z» вместо «102».
HUD_SCALE = 8
HUD_FIX = str.maketrans(
    {
        "l": "1",
        "I": "1",
        "|": "1",
        "i": "1",
        "z": "2",
        "Z": "2",
        "O": "0",
        "o": "0",
        "Q": "0",
        "S": "5",
        "s": "5",
        "B": "8",
        "g": "9",
        "q": "9",
        "T": "7",
        "A": "4",
        "G": "6",
        "b": "6",
    }
)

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


def parse_clock(text: str) -> dict[str, Any] | None:
    """Разбирает «HH:MM» или «HHMM» (OCR часто теряет двоеточие): 0–23 и 0–59."""
    match = CLOCK_RE.match(text)
    if match is not None:
        hours, minutes = int(match.group(1)), int(match.group(2))
    else:
        digits = DIGITS_RE.sub("", text)
        if len(digits) == 3:
            digits = "0" + digits
        if len(digits) != 4:
            return None
        hours, minutes = int(digits[:2]), int(digits[2:])
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        return None
    return {"clock": f"{hours:02d}:{minutes:02d}", "hours": hours, "minutes": minutes}


class OcrService:
    """Настоящий OCR: ddddocr читает цифры с PNG-снимка области часов."""

    def __init__(self, scale: int = 2) -> None:
        self._scale = scale
        self._engine = None

    def _ensure(self):
        if self._engine is None:
            import ddddocr

            self._engine = ddddocr.DdddOcr(show_ad=False)
        return self._engine

    def _open(self, image: bytes, invert: bool = False):
        from PIL import Image, ImageOps

        base = Image.open(io.BytesIO(image)).convert("L")
        if self._scale != 1:
            base = base.resize((base.width * self._scale, base.height * self._scale))
        return ImageOps.invert(base) if invert else base

    def _png(self, image) -> bytes:
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return buffer.getvalue()

    def read_clock(self, image: bytes) -> dict[str, Any] | None:
        for invert in (False, True):
            try:
                text = self._ensure().classification(self._png(self._open(image, invert)))
            except Exception:
                continue
            value = parse_clock(text)
            if value is not None:
                return value
        return None

    def read_hud_clock(
        self, image: bytes, region: Mapping[str, Any] | None = None
    ) -> dict[str, Any] | None:
        """Игровое время из области часов полного снимка экрана.

        `region` считает модуль `clock` по размеру кадра; здесь только пиксели.
        Белые цифры на тёмной плашке HUD мелкие (7 строк), поэтому снимок
        увеличивается и пробуется в обеих полярностях — ddddocr увереннее читает
        тёмный текст на светлом. Всё, что не сводится к 3–4 цифрам и диапазону
        00–23 / 00–59, — «не прочитано»: `None`, а не догадка.
        """
        from PIL import Image, ImageOps

        base = Image.open(io.BytesIO(image)).convert("RGB")
        if region is not None:
            left, top = int(region["left"]), int(region["top"])
            base = base.crop(
                (left, top, left + int(region["width"]), top + int(region["height"]))
            )
        gray = base.convert("L")
        big = gray.resize((gray.width * HUD_SCALE, gray.height * HUD_SCALE), Image.LANCZOS)
        for invert in (False, True):
            image_ready = ImageOps.invert(big) if invert else big
            try:
                text = self._ensure().classification(self._png(image_ready))
            except Exception:
                continue
            value = parse_clock(DIGITS_RE.sub("", text.translate(HUD_FIX)))
            if value is not None:
                return value
        return None


def nearest_bar_color(rgb: tuple[int, int, int]) -> str | None:
    """Имя цвета палитры, ближайшее к RGB; слишком далёкое — «неизвестно». """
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
        from PIL import Image

        base = Image.open(io.BytesIO(image)).convert("RGB")
        width, height = base.size
        if region is None:
            region = {
                "left": int(width * 0.25),
                "top": 0,
                "width": max(16, int(width * 0.5)),
                "height": max(2, int(height * 0.006)),
            }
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


class HeroRecognitionService:
    """Заглушка героев: метка `heroes:` в tEXt-чанке демо-кадра.

    Формат метки и сервисы: `requirements/modules.md` § 9.
    """

    def recognize(self, image: bytes) -> tuple[list[str], float]:
        marker = image.split(b"heroes:", 1)
        if len(marker) < 2:
            return [], 0.0
        names, _, tail = marker[1].lstrip(b"\x00").partition(b";")
        score, _, _ = tail.partition(b";")
        try:
            confidence = float(score)
        except ValueError:
            return [], 0.0
        heroes = [name for name in names.decode("utf-8", "replace").split(",") if name]
        return heroes, confidence


class ColorRecognitionService:
    """Заглушка цветов: метка `colors:Имя=цвет,...` в tEXt-чанке.

    Формат метки и сервисы: `requirements/modules.md` § 9.
    """

    def recognize(self, image: bytes) -> dict[str, str]:
        marker = image.split(b"colors:", 1)
        if len(marker) < 2:
            return {}
        head = marker[1].lstrip(b"\x00").split(b";", 1)[0]
        colors: dict[str, str] = {}
        for item in head.split(b","):
            name, _, color = item.partition(b"=")
            if name and color:
                colors[name.decode("utf-8", "replace")] = color.decode("utf-8", "replace")
        return colors


class PlayerRecognitionService:
    """Заглушка «герой ↔ игрок»: метка `players:` в tEXt-чанке.

    Формат метки и сервисы: `requirements/modules.md` § 9.
    """

    def recognize(self, image: bytes) -> dict[str, str]:
        marker = image.split(b"players:", 1)
        if len(marker) < 2:
            return {}
        head = marker[1].lstrip(b"\x00").split(b";", 1)[0]
        players: dict[str, str] = {}
        for item in head.split(b","):
            hero, _, player = item.partition(b"=")
            if hero and player:
                players[hero.decode("utf-8", "replace")] = player.decode("utf-8", "replace")
        return players


class PositionRecognitionService:
    """Заглушка позиций: метка `positions:цвет=x,y|...` в tEXt-чанке.

    Формат метки и сервисы: `requirements/modules.md` § 9.
    """

    def recognize(self, image: bytes) -> dict[str, tuple[int, int]]:
        marker = image.split(b"positions:", 1)
        if len(marker) < 2:
            return {}
        head = marker[1].lstrip(b"\x00").split(b";", 1)[0]
        positions: dict[str, tuple[int, int]] = {}
        for item in head.split(b"|"):
            color, _, coords = item.partition(b"=")
            x, _, y = coords.partition(b",")
            try:
                positions[color.decode("utf-8", "replace")] = (int(x), int(y))
            except ValueError:
                continue
        return positions
