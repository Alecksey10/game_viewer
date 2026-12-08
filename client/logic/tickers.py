"""Тикеры клиента: событие с периодом, которое клиент шлёт сам.

Свой payload задаёт `build`; значение по умолчанию — `{now}`. `contract` — половина
контракта того же файла модуля: из неё клиент берёт версию для рукопожатия.
Описание источника `time` и тестового тика: `requirements/modules.md` § 8, 10.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping


@dataclass(frozen=True)
class Ticker:
    id: str
    period: float
    build: Callable[[float], Any] | None = None
    contract: Any = None
    settings: Mapping[str, Any] | None = None

    @property
    def version(self) -> int | None:
        """Версия модуля для рукопожатия; без контракта — `None`."""
        return getattr(self.contract, "version", None)

    def payload(self, now: float) -> Any:
        return self.build(now) if self.build is not None else {"now": now}
