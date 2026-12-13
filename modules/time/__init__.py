"""`time` — время сессии от клиента: тикер раз в секунду, TTL 2 с.

Выход `{now}`; это сырой тикер сессии. Время игры с поправкой по часам HUD даёт
`game_time`; источник и отказ — `requirements/modules.md` § 8.
"""
from __future__ import annotations

from client.logic.tickers import Ticker
from core import Contract, define, shapes

module = define(
    Contract(
        id="time",
        kind="client",
        version=1,
        needs=(),
        output=shapes.object_(now=shapes.number()),
        input=shapes.object_(now=shapes.number()),
        ttl=2.0,
        latency="fast",
    )
)

ticker = Ticker("time", 1.0)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "time",
    "title": "Сессия",
    "fields": [
        {"key": "now", "label": "Секунд", "format": "round_float"},
    ],
}
