"""Логика клиента: тикеры, ответы на запросы и состояние. Без GUI-импортов."""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterable, Protocol

from .handlers import Handler
from .state import ClientState
from .tickers import Ticker

log = logging.getLogger(__name__)


def encode_payload(value: Any) -> Any:
    """Абстрактный интерфейс клиента: `Frame` — в конверт, остальное — как есть.

    Клиент не разбирает PNG и не ставит время: конверт знает только формат,
    байты, ширину и высоту. Сервер конверт тоже не разбирает — это делает
    `parse` модуля на своей стороне.
    """
    png = getattr(value, "png", None)
    if png is None:
        return value
    return {
        "format": "png",
        "data": base64.b64encode(png).decode("ascii"),
        "width": int(value.width),
        "height": int(value.height),
    }


class ClientTransport(Protocol):
    async def connect(self, capabilities: dict, cases: Iterable[str]) -> None: ...

    async def send_event(self, module_id: str, payload: Any) -> None: ...

    async def send_response(
        self, request_id: str, ok: bool, payload: Any = None, error: str | None = None
    ) -> None: ...

    async def send_command(self, kind: str, **params: Any) -> None: ...

    def receive(self) -> Any: ...


class ClientCore:
    def __init__(
        self,
        link: ClientTransport,
        handlers: Iterable[Handler],
        tickers: Iterable[Ticker] = (),
        state: ClientState | None = None,
        sources: Iterable[tuple[str, Any]] = (),
    ) -> None:
        self._link = link
        self._handlers = {handler.id: handler for handler in handlers}
        self._tickers = list(tickers)
        self._sources = list(sources)
        self.state = state or ClientState()
        self._started_at = time.monotonic()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="client-handler")

    def capabilities(self) -> dict:
        events = {ticker.id for ticker in self._tickers}
        events.update(module_id for module_id, _ in self._sources)
        return {
            "events": sorted(events),
            "handlers": sorted(self._handlers),
        }

    async def run(self, cases: Iterable[str] = ("gank",)) -> None:
        await self._link.connect(self.capabilities(), cases)
        # значение, которое клиент присылает один раз при подключении (не тикер)
        for module_id, payload in self._sources:
            await self._link.send_event(module_id, payload)
        self.state.set_status("online")
        self.state.notify("info", "client", "сессия подключена")
        tasks = [asyncio.create_task(self._ticker_loop(t), name=f"ticker:{t.id}") for t in self._tickers]
        tasks.append(asyncio.create_task(self._consume(), name="client-link"))
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            self._executor.shutdown(wait=False)

    async def _ticker_loop(self, ticker: Ticker) -> None:
        while True:
            await asyncio.sleep(ticker.period)
            # время сессии, а не эпоха: ганк считается от минуты игры
            elapsed = time.monotonic() - self._started_at
            await self._link.send_event(ticker.id, ticker.payload(elapsed))

    async def _consume(self) -> None:
        async for message in self._link.receive():
            kind = message.get("type")
            if kind == "request":
                await self._handle_request(message)
            elif kind == "notify":
                self.state.accept_notice(message)
            elif kind == "value":
                self.state.set_value(message["id"], message.get("payload"))
            elif kind == "expire":
                self.state.drop_value(message["id"])

    async def _handle_request(self, message: dict) -> None:
        request_id = message["request_id"]
        module_id = str(message.get("id", ""))
        handler = self._handlers.get(module_id)
        if handler is None:
            self.state.notify("warning", module_id or "запрос", "хендлер не объявлен")
            await self._link.send_response(request_id, False, error="хендлер не объявлен")
            return
        loop = asyncio.get_running_loop()
        try:
            value = await loop.run_in_executor(
                self._executor, handler.run, message.get("params")
            )
        except Exception as error:
            log.exception("хендлер %s упал", handler.id)
            self.state.notify("alert", handler.id, f"хендлер упал: {error}")
            await self._link.send_response(request_id, False, error=str(error))
        else:
            # снимок для GUI берётся здесь, а не из серверного значения:
            # по проводу байты идут размером, а /frame.png отдаёт сам клиент
            png = getattr(value, "png", None)
            if message.get("id") == "screen" and isinstance(png, (bytes, bytearray)):
                self.state.image = bytes(png)
            await self._link.send_response(request_id, True, payload=encode_payload(value))
