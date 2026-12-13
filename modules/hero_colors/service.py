"""Сервис `color_recognition`: заглушка цветов героев.

Читает метку `colors:Имя=цвет,...` в tEXt-чанке демо-кадра. Формат метки и
сервисы — `requirements/modules.md` § 9.
"""
from __future__ import annotations


class ColorRecognitionService:
    """Заглушка цветов: метка `colors:Имя=цвет,...` в tEXt-чанке."""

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
