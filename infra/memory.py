"""Транспорт в памяти: api и engine в одном процессе, без Redis.

Документация: `requirements/architecture/04_contracts.md` § 5.
"""
from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Mapping

CHANNELS = ("commands", "events", "tasks", "responses", "values")


class MemoryTransport:
    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue] = {name: asyncio.Queue() for name in CHANNELS}

    def _push(self, channel: str, message: Mapping[str, Any]) -> None:
        self._queues[channel].put_nowait(dict(message))

    async def _iter(self, channel: str) -> AsyncIterator[dict]:
        queue = self._queues[channel]
        while True:
            yield await queue.get()

    async def push_command(self, message: Mapping[str, Any]) -> None:
        self._push("commands", message)

    async def push_event(self, message: Mapping[str, Any]) -> None:
        self._push("events", message)

    async def push_task(self, message: Mapping[str, Any]) -> None:
        self._push("tasks", message)

    async def push_response(self, message: Mapping[str, Any]) -> None:
        self._push("responses", message)

    async def push_value(self, message: Mapping[str, Any]) -> None:
        self._push("values", message)

    def commands(self) -> AsyncIterator[dict]:
        return self._iter("commands")

    def events(self) -> AsyncIterator[dict]:
        return self._iter("events")

    def tasks(self) -> AsyncIterator[dict]:
        return self._iter("tasks")

    def responses(self) -> AsyncIterator[dict]:
        return self._iter("responses")

    def values(self) -> AsyncIterator[dict]:
        return self._iter("values")
