"""`StaticCapture` — периодические снимки из папки: проверка без экрана и без Dota.

Каждый `grab` отдаёт следующий файл по кругу, поэтому сервер получает настоящую
последовательность кадров: время и цвета героев меняются от снимка к снимку.
Источник тот же, что у `MssCapture` — `Frame` с PNG-байтами; клиент не знает,
что кадр взят из файла, а не с монитора.

Документация: `requirements/architecture/04_contracts.md` § 8.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Mapping, Sequence

from .base import Frame

SUFFIXES = (".jpg", ".jpeg", ".png")


class StaticCapture:
    def __init__(self, folder: str | Path = "static", names: Sequence[str] | None = None) -> None:
        from PIL import Image

        folder = Path(folder)
        paths = [folder / name for name in names] if names else sorted(folder.iterdir())
        self.paths = [path for path in paths if path.suffix.lower() in SUFFIXES]
        if not self.paths:
            raise ValueError(f"в {folder} нет снимков: ожидались {', '.join(SUFFIXES)}")
        self.frames = [Image.open(path).convert("RGB") for path in self.paths]
        self.calls = 0

    def size(self) -> tuple[int, int]:
        return self.frames[0].size

    def current(self) -> Path:
        """Файл, который отдаст следующий `grab`: видно, какой кадр смотрит сервер."""
        return self.paths[self.calls % len(self.paths)]

    def grab(self, region: Mapping[str, Any] | None = None) -> Frame:
        image = self.frames[self.calls % len(self.frames)].copy()
        self.calls += 1
        if region is not None:
            left, top = int(region["left"]), int(region["top"])
            image = image.crop(
                (left, top, left + int(region["width"]), top + int(region["height"]))
            )
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return Frame(image.width, image.height, buffer.getvalue())
