"""Сервис `color_recognition`: заглушка цветов героев.

Читает метку `colors:Имя=цвет,...` в tEXt-чанке демо-кадра. Формат метки и
сервисы — `requirements/modules.md` § 9.
"""
from __future__ import annotations


class ColorRecognitionService:
    """Цвета героев: метка демо-кадра или полоски настоящего снимка.

    У демо-кадра есть готовая метка `colors:Имя=цвет`. У настоящего снимка её
    нет: имена берутся из метки `heroes:`, а цвета — из полосок верхней панели
    (`BarColorService`), в порядке слотов. Без имён или полосок — пусто.
    """

    def recognize(self, image: bytes) -> dict[str, str]:
        marked = _marked_colors(image)
        if marked:
            return marked
        heroes = _marked_heroes(image)
        if not heroes:
            return {}
        from modules.player_colors.service import BarColorService

        bars = BarColorService().read(image)
        return {
            name: str(bar.get("color"))
            for name, bar in zip(heroes, bars)
            if bar.get("color")
        }


def _marked_colors(image: bytes) -> dict[str, str]:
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


def _marked_heroes(image: bytes) -> list[str]:
    marker = image.split(b"heroes:", 1)
    if len(marker) < 2:
        return []
    head = marker[1].lstrip(b"\x00").split(b";", 1)[0]
    return [
        name.decode("utf-8", "replace") for name in head.split(b",") if name
    ]
