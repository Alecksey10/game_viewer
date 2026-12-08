"""Транспорт Redis: потоки для команд, событий, задач и ответов; pub/sub для значений.

Документация: `requirements/implementation_plan.md` § 4.
"""
from __future__ import annotations

import json
from typing import Any, AsyncIterator, Mapping

import redis.asyncio as redis


class RedisTransport:
    def __init__(self, url: str = "redis://127.0.0.1:6379/0", prefix: str = "dota") -> None:
        self._redis = redis.Redis.from_url(url, decode_responses=True)
        self._prefix = prefix

    def _stream(self, channel: str) -> str:
        return f"{self._prefix}:{channel}"

    async def _push(self, channel: str, message: Mapping[str, Any]) -> None:
        await self._redis.xadd(
            self._stream(channel), {"data": json.dumps(message, ensure_ascii=False)}
        )

    async def _last_id(self, channel: str) -> str:
        entries = await self._redis.xrevrange(self._stream(channel), count=1)
        return entries[0][0] if entries else "0-0"

    async def _iter(self, channel: str) -> AsyncIterator[dict]:
        stream = self._stream(channel)
        last = await self._last_id(channel)
        while True:
            response = await self._redis.xread({stream: last}, block=1000, count=50)
            if not response:
                continue
            for _, entries in response:
                for entry_id, fields in entries:
                    last = entry_id
                    yield json.loads(fields["data"])

    async def push_command(self, message: Mapping[str, Any]) -> None:
        await self._push("commands", message)

    async def push_event(self, message: Mapping[str, Any]) -> None:
        await self._push("events", message)

    async def push_task(self, message: Mapping[str, Any]) -> None:
        await self._push("tasks", message)

    async def push_response(self, message: Mapping[str, Any]) -> None:
        await self._push("responses", message)

    async def push_value(self, message: Mapping[str, Any]) -> None:
        await self._redis.publish(
            self._stream("values"), json.dumps(message, ensure_ascii=False)
        )

    def commands(self) -> AsyncIterator[dict]:
        return self._iter("commands")

    def events(self) -> AsyncIterator[dict]:
        return self._iter("events")

    def tasks(self) -> AsyncIterator[dict]:
        return self._iter("tasks")

    def responses(self) -> AsyncIterator[dict]:
        return self._iter("responses")

    async def values(self) -> AsyncIterator[dict]:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(self._stream("values"))
        try:
            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message is None:
                    continue
                yield json.loads(message["data"])
        finally:
            await pubsub.unsubscribe(self._stream("values"))
            await pubsub.aclose()
