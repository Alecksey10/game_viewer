"""Модуль: контракт, поведение `run` и разбор ответа клиента.

Документация: `requirements/architecture/04_contracts.md` § 1 и § 4.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

from .contract import Contract
from .events import Inbox
from .heap import ValueView


class Ctx(Protocol):
    """То, что видит run: чтение входов, публикация, время, отмена и повторный запрос."""

    def get(self, id: str) -> ValueView | None: ...

    def config(self, key: str, default: Any = ...) -> Any: ...

    def publish(self, value: Any) -> None: ...

    def refresh(self, id: str) -> None: ...

    def service(self, name: str) -> Any: ...

    def now(self) -> float: ...

    @property
    def signal(self) -> asyncio.Event: ...


class Unsatisfied(Exception):
    """Ответ клиента не подошёл: модуль просит данные заново."""


Run = Callable[[Inbox, Ctx], Awaitable[None]]
Parse = Callable[[Any], Any]


@dataclass(frozen=True)
class Module:
    contract: Contract
    run: Run | None = None
    parse: Parse | None = None


def define(contract: Contract, run: Run | None = None, parse: Parse | None = None) -> Module:
    return Module(contract=contract, run=run, parse=parse)
