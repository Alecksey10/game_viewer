"""События шины и очередь модуля: ready, update, expire.

Документация: `requirements/architecture/04_contracts.md` § 5.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum


class EventKind(str, Enum):
    READY = "ready"
    UPDATE = "update"
    EXPIRE = "expire"


@dataclass(frozen=True)
class Event:
    kind: EventKind
    id: str


_CLOSED = object()


class Inbox:
    """Поток событий одного модуля.

    Повторные `update` одного `id` до чтения сливаются: очередь не растёт.
    """

    def __init__(self) -> None:
        self._queue: asyncio.Queue[object] = asyncio.Queue()
        self._pending_updates: set[str] = set()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def push(self, event: Event) -> None:
        if self._closed:
            return
        if event.kind is EventKind.UPDATE:
            if event.id in self._pending_updates:
                return
            self._pending_updates.add(event.id)
        self._queue.put_nowait(event)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._queue.put_nowait(_CLOSED)

    def __aiter__(self) -> "Inbox":
        return self

    async def __anext__(self) -> Event:
        item = await self._queue.get()
        if item is _CLOSED:
            raise StopAsyncIteration
        assert isinstance(item, Event)
        if item.kind is EventKind.UPDATE:
            self._pending_updates.discard(item.id)
        return item
