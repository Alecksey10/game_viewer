"""Сервис `ocr`: цифры часов HUD с PNG-снимка области часов.

Модуль `clock` не импортирует OCR-библиотеку: он объявляет `uses=("ocr",)` и
зовёт `ctx.service("ocr")`. Замена движка (pytesseract, easyocr) не трогает
контракт и `run`. Документация — `requirements/architecture/04_contracts.md` § 4,
`requirements/module_system.md` § 4.
"""
from __future__ import annotations

import io
import re
from typing import Any, Mapping

CLOCK_RE = re.compile(r"^\s*(\d{1,3})\s*:\s*(\d{2})\s*$")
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


def parse_clock(text: str) -> dict[str, Any] | None:
    """Разбирает «MM:SS» или «MMSS» (OCR часто теряет двоеточие): 0–999 и 0–59.

    Часы HUD Dota идут минутами и секундами: «1:36» — это 96 секунд игры,
    а не час и 36 минут. Больше 999 минут — не время: OCR ошибся.
    """
    match = CLOCK_RE.match(text)
    if match is not None:
        minutes, seconds = int(match.group(1)), int(match.group(2))
    else:
        digits = DIGITS_RE.sub("", text)
        if len(digits) == 3:
            digits = "0" + digits
        if len(digits) != 4:
            return None
        minutes, seconds = int(digits[:2]), int(digits[2:])
    if not (0 <= minutes <= 999 and 0 <= seconds <= 59):
        return None
    return {
        "clock": f"{minutes:02d}:{seconds:02d}",
        "minutes": minutes,
        "seconds": seconds,
    }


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
        00–999 / 00–59, — «не прочитано»: `None`, а не догадка.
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
