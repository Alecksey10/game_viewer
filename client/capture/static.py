"""`StaticCapture` — периодические снимки из папки: проверка без экрана и без Dota.

Каждый `grab` отдаёт следующий файл по кругу, поэтому сервер получает настоящую
последовательность кадров: время и цвета героев меняются от снимка к снимку.
Источник тот же, что у `MssCapture` — `Frame` с PNG-байтами; клиент не знает,
что кадр взят из файла, а не с монитора.

Документация: `requirements/architecture/04_contracts.md` § 8.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .base import Frame

SUFFIXES = (".jpg", ".jpeg", ".png")
LABELS = "heroes.json"


class StaticCapture:
    def __init__(self, folder: str | Path = "static", names: Sequence[str] | None = None) -> None:
        from PIL import Image

        folder = Path(folder)
        paths = [folder / name for name in names] if names else sorted(folder.iterdir())
        self.paths = [path for path in paths if path.suffix.lower() in SUFFIXES]
        if not self.paths:
            raise ValueError(f"в {folder} нет снимков: ожидались {', '.join(SUFFIXES)}")
        self.frames = [Image.open(path).convert("RGB") for path in self.paths]
        self.labels = _labels(folder / LABELS)
        self.calls = 0

    def size(self) -> tuple[int, int]:
        return self.frames[0].size

    def current(self) -> Path:
        """Файл, который отдаст следующий `grab`: видно, какой кадр смотрит сервер."""
        return self.paths[self.calls % len(self.paths)]

    def grab(self, region: Mapping[str, Any] | None = None) -> Frame:
        index = self.calls % len(self.frames)
        path = self.paths[index]
        image = self.frames[index].copy()
        self.calls += 1
        if region is not None:
            left, top = int(region["left"]), int(region["top"])
            image = image.crop(
                (left, top, left + int(region["width"]), top + int(region["height"]))
            )
        markers = _markers(self.labels.get(path.name)) if region is None else None
        buffer = io.BytesIO()
        if markers:
            from PIL import PngImagePlugin

            info = PngImagePlugin.PngInfo()
            for key, text in markers.items():
                info.add_text(key, text)
            image.save(buffer, "PNG", pnginfo=info)
        else:
            image.save(buffer, "PNG")
        return Frame(image.width, image.height, buffer.getvalue())


def _labels(path: Path) -> dict[str, Any]:
    """Подписи героев рядом со снимками: имя файла → {"heroes": [...]}."""
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _markers(label: Any) -> dict[str, str] | None:
    """Метка для сервиса `heroes`: те же имена, что видны на снимке."""
    heroes = label.get("heroes") if isinstance(label, Mapping) else None
    if not heroes:
        return None
    names = ",".join(str(name) for name in heroes)
    return {"heroes:": f"{names};1.0;"}
