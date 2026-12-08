"""`probe_tick` — тестовый источник: тик клиента раз в секунду.

Начало проверочной цепочки; основная логика от него не зависит.
Описание цепочки: `requirements/modules.md` § 10.
"""
from __future__ import annotations

import itertools

from client.logic.tickers import Ticker
from core import Contract, define, shapes

counter = itertools.count(1)

module = define(
    Contract(
        id="probe_tick",
        kind="client",
        version=1,
        needs=(),
        output=shapes.object_(tick=shapes.integer(), at=shapes.number()),
        ttl=3.0,
        latency="fast",
    )
)

ticker = Ticker("probe_tick", 1.0, build=lambda now: {"tick": next(counter), "at": now})
