"""Сервис `hero_recognition`: заглушка распознавания героев.

Читает метку `heroes:` в tEXt-чанке демо-кадра. Формат метки и сервисы —
`requirements/modules.md` § 9.
"""
from __future__ import annotations


class HeroRecognitionService:
    """Заглушка героев: метка `heroes:` в tEXt-чанке демо-кадра."""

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
