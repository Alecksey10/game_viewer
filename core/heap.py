"""Куча: единственное место, где хранятся значения с версией и временем.

Документация: `requirements/architecture/04_contracts.md` § 5.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ValueView:
    value: Any
    at: float
    version: int


@dataclass(frozen=True)
class _Stored:
    value: Any
    at: float
    version: int
    ttl: float | str


class Heap:
    def __init__(self) -> None:
        self._values: dict[str, _Stored] = {}
        self._versions: Counter[str] = Counter()

    def get(self, module_id: str) -> ValueView | None:
        stored = self._values.get(module_id)
        if stored is None:
            return None
        return ValueView(stored.value, stored.at, stored.version)

    def publish(self, module_id: str, value: Any, ttl: float | str, now: float) -> ValueView:
        self._versions[module_id] += 1
        stored = _Stored(value, now, self._versions[module_id], ttl)
        self._values[module_id] = stored
        return ValueView(stored.value, stored.at, stored.version)

    def ttl(self, module_id: str) -> float | str | None:
        stored = self._values.get(module_id)
        return None if stored is None else stored.ttl

    def age(self, module_id: str, now: float) -> float | None:
        stored = self._values.get(module_id)
        return None if stored is None else now - stored.at
