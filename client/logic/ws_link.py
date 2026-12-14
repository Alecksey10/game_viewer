"""Линк клиента к серверу: WebSocket, регистрация, seq и буфер на разрыв.

Документация: `requirements/architecture/02_communication.md` (поток от клиента),
`requirements/modules.md` § 12 (рукопожатие и `ready`).
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator, Iterable

log = logging.getLogger(__name__)


class WsClientLink:
    def __init__(self, url: str, session_id: str, buffer_limit: int = 100) -> None:
        self._url = url
        self._session_id = session_id
        self._buffer_limit = buffer_limit
        self._ws = None
        self._seq = 0
        self._buffer: list[dict] = []
        self._events: list[str] = []
        self._handlers: list[str] = []
        self._cases: list[str] = []
        self._protocol = 1
        self._modules: list[dict] = []

    @property
    def url(self) -> str:
        """Текущий адрес сервера."""
        return self._url

    async def set_url(self, url: str) -> None:
        """Меняет адрес сервера: соединение закрывается, линк переподключается сам."""
        self._url = url
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass

    async def connect(self, capabilities: dict, cases: Iterable[str]) -> None:
        self._events = list(capabilities.get("events", []))
        self._handlers = list(capabilities.get("handlers", []))
        self._cases = list(cases)
        self._protocol = int(capabilities.get("protocol", 1))
        self._modules = list(capabilities.get("modules") or [])
        while True:
            try:
                await self._open()
                return
            except Exception:
                log.warning("сессия %s: сервер недоступен, повтор", self._session_id)
                await asyncio.sleep(1.0)

    async def _open(self) -> None:
        import websockets

        self._ws = await websockets.connect(self._url)
        await self._ws.send(
            json.dumps(
                {
                    "type": "register",
                    "session_id": self._session_id,
                    "protocol": self._protocol,
                    "modules": self._modules,
                    "events": self._events,
                    "handlers": self._handlers,
                    "cases": self._cases,
                }
            )
        )
        pending, self._buffer = self._buffer, []
        for message in pending:
            await self._ws.send(json.dumps(message))
        log.info("сессия %s подключена", self._session_id)

    async def send_event(
        self, module_id: str, payload: Any, version: int | None = None
    ) -> None:
        """Событие модуля; `version` — версия контракта для рукопожатия и сверки."""
        self._seq += 1
        message = {"type": "event", "id": module_id, "seq": self._seq, "payload": payload}
        if version is not None:
            message["v"] = int(version)
        await self._send(message)

    async def send_ready(
        self,
        module_id: str,
        request_id: str,
        version: int | None = None,
        at: float | None = None,
    ) -> None:
        """«Готово»: клиент снял кадр и сейчас пришлёт ответ.

        Это событие шины, а не команда: сервер объявляет подписчикам, что
        значение модуля готово, а данные едут следующим сообщением `response`.
        """
        message = {"type": "ready", "id": module_id, "request_id": request_id}
        if version is not None:
            message["v"] = int(version)
        if at is not None:
            message["at"] = float(at)
        await self._send(message)

    async def send_response(
        self, request_id: str, ok: bool, payload: Any = None, error: str | None = None
    ) -> None:
        await self._send(
            {
                "type": "response",
                "request_id": request_id,
                "ok": ok,
                "payload": payload,
                "error": error,
            }
        )

    async def send_command(self, kind: str, **params: Any) -> None:
        await self._send({"type": "command", "kind": kind, **params})

    async def _send(self, message: dict) -> None:
        try:
            await self._ws.send(json.dumps(message))
        except Exception:
            self._buffer.append(message)
            if len(self._buffer) > self._buffer_limit:
                del self._buffer[: -self._buffer_limit]

    async def receive(self) -> AsyncIterator[dict]:
        while True:
            try:
                raw = await self._ws.recv()
            except Exception:
                await self._reconnect()
                continue
            yield json.loads(raw)

    async def _reconnect(self) -> None:
        # старый сокет закрываем сами: иначе сервер может отцепить новую очередь
        stale, self._ws = self._ws, None
        if stale is not None:
            try:
                await stale.close()
            except Exception:
                pass
        while True:
            await asyncio.sleep(1.0)
            try:
                await self._open()
                log.info("сессия %s переподключена", self._session_id)
                return
            except Exception:
                log.warning("сессия %s: переподключение не удалось", self._session_id)
