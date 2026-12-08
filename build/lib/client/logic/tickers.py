"""Тикеры клиента: событие с периодом, которое клиент шлёт сам.

Свой payload задаёт `build`; значение по умолчанию — `{now}`.
Описание источника `time` и тестового тика: `requirements/modules.md` § 8, 10.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Ticker:
    id: str
    period: float
    build: Callable[[float], Any] | None = None

    def payload(self, now: float) -> Any:
        return self.build(now) if self.build is not None else {"now": now}
