"""Логика клиента: тикеры, ответы на запросы и состояние. Без GUI-импортов.

Документация: `requirements/architecture/04_contracts.md` § 4 (клиентская часть),
`requirements/modules.md` § 12 (рукопожатие и `ready`).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterable, Mapping, Protocol

from core import compat, shapes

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

    async def send_event(
        self, module_id: str, payload: Any, version: int | None = None
    ) -> None: ...

    async def send_ready(
        self,
        module_id: str,
        request_id: str,
        version: int | None = None,
        at: float | None = None,
    ) -> None: ...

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
        contracts: Mapping[str, Any] | None = None,
    ) -> None:
        self._link = link
        self._handlers = {handler.id: handler for handler in handlers}
        self._tickers = list(tickers)
        self._sources = list(sources)
        # контракты половин: из хендлеров/тикеров и из каталога (для sources)
        self._contracts: dict[str, Any] = dict(contracts or {})
        for half in (*self._handlers.values(), *self._tickers):
            contract = getattr(half, "contract", None)
            if contract is not None:
                self._contracts.setdefault(contract.id, contract)
        self.state = state or ClientState()
        self._started_at = time.monotonic()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="client-handler")

    def manifest(self) -> list[dict]:
        """Манифест клиентских половин: id, вид, версия и хеш контракта.

        Сервер сверяет его со своим реестром и возвращает вердикты; модуль без
        контракта объявляется как версия 1 без хеша (совместимость со старыми половинами).
        """
        events = {ticker.id for ticker in self._tickers}
        events.update(module_id for module_id, _ in self._sources)
        module_ids = sorted(set(self._handlers) | events)
        result = []
        for module_id in module_ids:
            contract = self._contracts.get(module_id)
            if contract is None:
                result.append({"id": module_id, "version": 1, "hash": None})
            else:
                projection = contract.manifest()
                result.append(
                    {
                        "id": module_id,
                        "kind": projection["kind"],
                        "version": projection["version"],
                        "hash": projection["hash"],
                    }
                )
        return result

    def capabilities(self) -> dict:
        events = {ticker.id for ticker in self._tickers}
        events.update(module_id for module_id, _ in self._sources)
        return {
            "protocol": compat.PROTOCOL,
            "events": sorted(events),
            "handlers": sorted(self._handlers),
            "modules": self.manifest(),
        }

    async def run(self, cases: Iterable[str] = ("gank",)) -> None:
        await self._link.connect(self.capabilities(), cases)
        # значение, которое клиент присылает один раз при подключении (не тикер)
        for module_id, payload in self._sources:
            await self._send_event(module_id, payload)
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
            await self._send_event(ticker.id, ticker.payload(elapsed))

    async def _send_event(self, module_id: str, payload: Any) -> None:
        """Событие с версией контракта и проверкой объявленной формы."""
        contract = self._contracts.get(module_id)
        if contract is not None and contract.input is not None:
            if not shapes.matches(contract.input, payload):
                self.state.notify(
                    "warning", module_id, "событие не соответствует объявленной форме"
                )
        version = getattr(contract, "version", None)
        await self._link.send_event(module_id, payload, version=version)

    async def _consume(self) -> None:
        async for message in self._link.receive():
            kind = message.get("type")
            if kind == "request":
                await self._handle_request(message)
            elif kind == "notify":
                self.state.accept_notice(message)
            elif kind == "value":
                self.state.set_value(message["id"], message.get("payload"))
            elif kind == "ready":
                self.state.set_ready(
                    message["id"], message.get("at"), message.get("dependents")
                )
            elif kind == "expire":
                self.state.drop_value(message["id"])
            elif kind == "registered":
                policy = self._policy()
                notes = self.state.set_modules(
                    message.get("server"),
                    message.get("verdicts"),
                    message.get("protocol"),
                    policy,
                )
                if notes and policy == "strict":
                    raise RuntimeError("рукопожатие не прошло: " + "; ".join(notes))
            elif kind == "error":
                self.state.notify(
                    "warning",
                    str(message.get("id") or "сервер"),
                    str(message.get("message") or message.get("code") or "ошибка сервера"),
                )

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
            payload = encode_payload(value)
            self._check_response(handler.id, payload)
            # «Снимок готов» объявляется до данных: сервер разошлёт подписчикам
            # готовность, а значение опубликует из ответа ниже. Оба сообщения
            # коррелируют по request_id, поэтому потеря "ready" не рвёт сессию.
            contract = self._contracts.get(handler.id)
            send_ready = getattr(self._link, "send_ready", None)
            if send_ready is not None:
                await send_ready(
                    handler.id,
                    request_id,
                    version=getattr(contract, "version", None),
                    at=time.time(),
                )
            await self._link.send_response(request_id, True, payload=payload)

    def _policy(self) -> str:
        """Политика рукопожатия из `client.json`: warn по умолчанию."""
        from client import config

        value = str(config.modules_config().get("policy") or "warn")
        return value if value in ("warn", "strict", "ignore") else "warn"

    def _check_response(self, module_id: str, payload: Any) -> None:
        """Ответ на запрос сервера тоже сверяется с объявленной формой."""
        contract = self._contracts.get(module_id)
        if contract is None or contract.input is None:
            return
        if not shapes.matches(contract.input, payload):
            self.state.notify("warning", module_id, "ответ не соответствует объявленной форме")
