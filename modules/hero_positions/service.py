"""Сервис `position_recognition`: заглушка позиций героев.

Читает метку `positions:цвет=x,y|...` в tEXt-чанке демо-кадра. Формат метки и
сервисы — `requirements/modules.md` § 9.
"""
from __future__ import annotations


class PositionRecognitionService:
    """Заглушка позиций: метка `positions:цвет=x,y|...` в tEXt-чанке."""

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
