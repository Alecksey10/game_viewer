"""Линк engine к клиенту: задача в поток, ожидание ответа по request_id.

Документация: `requirements/architecture/04_contracts.md` § 4.
"""
from __future__ import annotations

import asyncio
import uuid
from typing import Any, Mapping


class TransportClientLink:
    def __init__(self, transport, session_id: str) -> None:
        self._transport = transport
        self._session_id = session_id
        self._pending: dict[str, asyncio.Future] = {}

    async def request(self, module_id: str, params: Mapping[str, Any] | None = None) -> Any:
        request_id = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        await self._transport.push_task(
            {
                "session_id": self._session_id,
                "request_id": request_id,
                "id": module_id,
                "params": dict(params or {}),
            }
        )
        try:
            return await future
        finally:
            self._pending.pop(request_id, None)

    def resolve(self, message: Mapping[str, Any]) -> None:
        future = self._pending.pop(message.get("request_id", ""), None)
        if future is None or future.done():
            return
        if message.get("ok"):
            future.set_result(message.get("payload"))
        else:
            future.set_exception(RuntimeError(message.get("error") or "ошибка клиента"))
