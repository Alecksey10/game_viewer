"""Сервис `player_recognition`: заглушка «герой ↔ игрок».

Читает метку `players:` в tEXt-чанке демо-кадра. Формат метки и сервисы —
`requirements/modules.md` § 9.
"""
from __future__ import annotations


class PlayerRecognitionService:
    """Заглушка «герой ↔ игрок»: метка `players:` в tEXt-чанке."""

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
