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
# Белый текст на тёмной плашке: порог убирает шум JPEG и сглаживание при
# масштабировании, из-за которых OCR путает 1 с 18 и 5 с 3.
HUD_THRESHOLD = 150
# Размер области часов в долях кадра: те же, что у `region_for` модуля.
HUD_BOX_WIDTH = 0.024
HUD_BOX_HEIGHT = 0.017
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

        Без `region` область ищется сама: белые цифры в верхней части по центру.
        Затем один и тот же срез читается со сдвигами −2…+2 по горизонтали, и
        берётся значение, которое повторилось. Один срез ошибается на соседней
        цифре (`1` как `18`), голосование это отсекает.
        """
        from PIL import Image

        base = Image.open(io.BytesIO(image)).convert("RGB")
        if region is not None:
            return self._read_region(
                base,
                {
                    "left": int(region["left"]),
                    "top": int(region["top"]),
                    "width": int(region["width"]),
                    "height": int(region["height"]),
                },
            )
        auto = self._auto_region(base)
        if auto is None:
            return None
        box, digits = auto
        # Сырой срез лучше на резком мелком тексте, порог — на крупном и
        # размытом. Порядок задаёт число цифр: `18:36` вместо `1:36` не пройдёт.
        value = self._consensus(base, box, digits, threshold=None)
        if value is not None:
            return value
        return self._consensus(base, box, digits, threshold=HUD_THRESHOLD)

    def _consensus(
        self,
        base,
        box: Mapping[str, int],
        digits: int,
        threshold: int | None,
    ) -> dict[str, Any] | None:
        """Время, которое повторилось на нескольких соседних срезах."""
        from collections import Counter
        from PIL import Image

        source = base
        if threshold is not None:
            source = base.convert("L").point(
                lambda pixel: 255 if pixel > threshold else 0
            ).convert("RGB")
        reads: list[tuple[dict[str, Any], dict[str, int]]] = []
        for dx in (-2, -1, 0, 1, 2):
            shifted = {
                **box,
                "left": max(0, int(box["left"]) + dx),
            }
            shifted["width"] = min(
                int(shifted["width"]), base.width - int(shifted["left"])
            )
            found = self._read_raw(source, shifted)
            # Больше цифр, чем полос в рамке, — OCR дописал лишнюю (`18:36`
            # вместо `1:36`). Меньше — допустимо: двоеточие могло не попасть.
            if found is not None and found[1] <= digits:
                reads.append((found[0], shifted))
        if not reads:
            return None
        counts = Counter(value["clock"] for value, _ in reads)
        clock, count = counts.most_common(1)[0]
        if count < 2:
            return None
        return next(value for value, _ in reads if value["clock"] == clock)

    def _read_region(
        self, base, region: Mapping[str, int], threshold: int | None = None
    ) -> dict[str, Any] | None:
        found = self._read_raw(base, region, threshold)
        return found[0] if found is not None else None

    def _read_raw(
        self, base, region: Mapping[str, int], threshold: int | None = None
    ) -> tuple[dict[str, Any], int] | None:
        """Время и число цифр, которое OCR увидел в сыром тексте."""
        from PIL import Image, ImageOps

        left, top = int(region["left"]), int(region["top"])
        crop = base.crop(
            (left, top, left + int(region["width"]), top + int(region["height"]))
        )
        gray = crop.convert("L")
        if threshold is not None:
            gray = gray.point(lambda pixel: 255 if pixel > threshold else 0)
        big = gray.resize((gray.width * HUD_SCALE, gray.height * HUD_SCALE), Image.LANCZOS)
        for invert in (False, True):
            image_ready = ImageOps.invert(big) if invert else big
            try:
                text = self._ensure().classification(self._png(image_ready))
            except Exception:
                continue
            digits = DIGITS_RE.sub("", text.translate(HUD_FIX))
            value = parse_clock(digits)
            if value is not None:
                return value, len(digits)
        return None

    def _auto_region(self, base) -> tuple[dict[str, int], int] | None:
        """Область цифр часов и их число: группа белых знаков сверху по центру."""
        import numpy as np

        gray = base.convert("L")
        width, height = gray.size
        left, right = int(width * 0.45), int(width * 0.55)
        bottom = max(1, int(height * 0.08))
        band = np.asarray(gray.crop((left, 0, right, bottom)))
        mask = band > 170
        items = _components(mask, width, height)
        groups: list[list[tuple[int, int, int, int]]] = []
        for item in items:
            for group in groups:
                top = min(part[1] for part in group)
                bottom_edge = max(part[3] for part in group)
                overlap = min(bottom_edge, item[3]) - max(top, item[1]) + 1
                gap = min(
                    abs(item[0] - max(part[2] for part in group)),
                    abs(min(part[0] for part in group) - item[2]),
                )
                if overlap > 0 and gap < max(2, int(width * 0.02)):
                    group.append(item)
                    break
            else:
                groups.append([item])
        best: list[tuple[int, int, int, int]] | None = None
        best_score: tuple[int, float] | None = None
        for group in groups:
            if len(group) < 3:
                continue
            x0 = min(part[0] for part in group) + left
            x1 = max(part[2] for part in group) + left
            score = (len(group), -abs((x0 + x1) / 2 - width / 2))
            if best_score is None or score > best_score:
                best, best_score = group, score
        if best is None:
            return None
        gx0 = min(part[0] for part in best)
        gx1 = max(part[2] for part in best)
        gy0 = min(part[1] for part in best)
        gy1 = max(part[3] for part in best)
        digits = _digit_runs(mask, gx0, gy0, gx1, gy1)
        x0 = gx0 + left
        x1 = gx1 + left
        y0 = gy0
        y1 = gy1
        # Размер берём из долей кадра, а центр — из найденных цифр: OCR
        # ошибается от сдвига среза на 1–2 пикселя, поэтому срез должен быть
        # таким же, как у проверенной области часов.
        box_width = max(10, int(width * HUD_BOX_WIDTH))
        box_height = max(8, int(height * HUD_BOX_HEIGHT))
        region = {
            "left": max(0, int((x0 + x1) / 2 - box_width / 2)),
            "top": max(0, int((y0 + y1) / 2 - box_height / 2)),
            "width": box_width,
            "height": box_height,
        }
        region["width"] = min(region["width"], width - region["left"])
        region["height"] = min(region["height"], height - region["top"])
        return region, digits


def _digit_runs(mask, x0: int, y0: int, x1: int, y1: int) -> int:
    """Число знаков в рамке: полосы во всю высоту; точки двоеточия низкие."""
    columns = mask[y0 : y1 + 1, x0 : x1 + 1]
    filled = columns.any(axis=0)
    height = y1 - y0 + 1
    count = 0
    start: int | None = None
    for x in range(len(filled) + 1):
        active = x < len(filled) and bool(filled[x])
        if active and start is None:
            start = x
            continue
        if active or start is None:
            continue
        span = columns[:, start:x].any(axis=1)
        rows = [index for index, value in enumerate(span) if value]
        if rows and max(rows) - min(rows) + 1 >= height * 0.6:
            count += 1
        start = None
    return count


def _components(
    mask, width: int, height: int
) -> list[tuple[int, int, int, int]]:
    """Связные белые пятна: кандидаты в цифры часов."""
    import numpy as np
    from collections import deque

    rows, cols = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    result: list[tuple[int, int, int, int]] = []
    max_width = max(4, int(width * 0.04))
    max_height = max(4, int(height * 0.05))
    for y in range(rows):
        for x in range(cols):
            if not mask[y, x] or seen[y, x]:
                continue
            queue = deque([(y, x)])
            seen[y, x] = True
            points = []
            while queue:
                cy, cx = queue.popleft()
                points.append((cy, cx))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if (
                            0 <= ny < rows
                            and 0 <= nx < cols
                            and mask[ny, nx]
                            and not seen[ny, nx]
                        ):
                            seen[ny, nx] = True
                            queue.append((ny, nx))
            ys = [point[0] for point in points]
            xs = [point[1] for point in points]
            w = max(xs) - min(xs) + 1
            h = max(ys) - min(ys) + 1
            if 1 <= w <= max_width and 3 <= h <= max_height:
                result.append((min(xs), min(ys), max(xs), max(ys)))
    return result
