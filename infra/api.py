"""FastAPI-транспорт: регистрация, события, снимок и линк к клиенту.

Документация: `requirements/implementation_plan.md` § 4 (транспорт),
`requirements/architecture/04_contracts.md` § 2 (рукопожатие).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from core import Notice, compat, jsonable

log = logging.getLogger(__name__)


class SessionIn(BaseModel):
    session_id: str
    events: list[str] = Field(default_factory=list)
    handlers: list[str] = Field(default_factory=list)
    cases: list[str] = Field(default_factory=lambda: ["gank"])


class EventIn(BaseModel):
    session_id: str
    seq: int
    id: str
    payload: Any = None


class CaptureIn(BaseModel):
    session_id: str


class LinkHub:
    """Очереди по сессиям: задачи и значения движка уходят в нужный WebSocket."""

    def __init__(self, transport: Any) -> None:
        self._transport = transport
        self._queues: dict[str, asyncio.Queue] = {}
        self._task: asyncio.Task | None = None

    def attach(self, session_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._queues[session_id] = queue
        return queue

    def detach(self, session_id: str, queue: asyncio.Queue | None = None) -> None:
        """Отцепляет только свою очередь: закрытие старого сокета не уносит новый."""
        if queue is None or self._queues.get(session_id) is queue:
            self._queues.pop(session_id, None)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._fan_out(), name="api-link-hub")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def _fan_out(self) -> None:
        tasks = [asyncio.create_task(self._tasks()), asyncio.create_task(self._values())]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()

    async def _tasks(self) -> None:
        async for message in self._transport.tasks():
            queue = self._queues.get(message["session_id"])
            if queue is None:
                continue
            queue.put_nowait(
                {
                    "type": "request",
                    "request_id": message["request_id"],
                    "id": message["id"],
                    "params": message.get("params") or {},
                }
            )

    async def _values(self) -> None:
        async for message in self._transport.values():
            queue = self._queues.get(message["session_id"])
            if queue is None:
                continue
            if message.get("kind") == "notify":
                queue.put_nowait({"type": "notify", "notice": message.get("notice")})
            elif message.get("kind") == "expire":
                queue.put_nowait({"type": "expire", "id": message["id"]})
            elif message.get("kind") == "ready":
                queue.put_nowait(
                    {
                        "type": "ready",
                        "id": message["id"],
                        "request_id": message.get("request_id"),
                        "at": message.get("at"),
                        "dependents": message.get("dependents") or [],
                    }
                )
            else:
                queue.put_nowait(
                    {"type": "value", "id": message["id"], "payload": message.get("payload")}
                )


async def _send(websocket: WebSocket, queue: asyncio.Queue) -> None:
    while True:
        # значения модулей содержат PNG-байты: в JSON они идут размером
        await websocket.send_json(jsonable(await queue.get()))


async def _handle(
    transport: Any, session_id: str, message: dict, registry: Any = None
) -> list[dict]:
    """Разбирает сообщение клиента; возвращает ответы, которые надо ему отправить."""
    kind = message.get("type")
    if kind == "event":
        module_id = str(message.get("id", ""))
        if registry is not None and module_id in registry:
            contract = registry.contracts().get(module_id)
            problem = compat.event_problem(contract, message.get("v"), message.get("payload"))
            if problem is not None:
                return [
                    {"type": "error", "code": "module_event", "id": module_id, "message": problem}
                ]
        await transport.push_event(
            {
                "session_id": session_id,
                "seq": int(message["seq"]),
                "id": module_id,
                "payload": message.get("payload"),
            }
        )
    elif kind == "ready":
        # «Снимок готов»: данные придут ответом, а это событие уже можно
        # объявить подписчикам шины (какие модули этим значением разбудятся).
        module_id = str(message.get("id", ""))
        contract = registry.contracts().get(module_id) if registry is not None else None
        problem = None
        if registry is not None and contract is None:
            problem = f"модуль {module_id!r} не объявлен на сервере"
        elif contract is not None and contract.kind != "requested":
            problem = f"{module_id}: готовность объявляет только requested-модуль"
        elif contract is not None and message.get("v") is not None:
            try:
                version = int(message["v"])
            except (TypeError, ValueError):
                problem = f"{module_id}: версия готовности не число"
            else:
                if version != contract.version:
                    problem = (
                        f"{module_id}: готовность версии {version}, "
                        f"сервер ждёт {contract.version}"
                    )
        if problem is not None:
            return [
                {"type": "error", "code": "module_ready", "id": module_id, "message": problem}
            ]
        dependents = sorted(registry.dependents(module_id)) if registry is not None else []
        await transport.push_value(
            {
                "kind": "ready",
                "session_id": session_id,
                "id": module_id,
                "request_id": message.get("request_id"),
                "at": message.get("at"),
                "dependents": dependents,
            }
        )
    elif kind == "response":
        await transport.push_response(
            {
                "session_id": session_id,
                "request_id": message["request_id"],
                "ok": bool(message.get("ok")),
                "payload": message.get("payload"),
                "error": message.get("error"),
            }
        )
    elif kind == "command":
        await transport.push_command(
            {
                "kind": message["kind"],
                "session_id": session_id,
                **{
                    key: value
                    for key, value in message.items()
                    if key not in ("type", "kind", "session_id")
                },
            }
        )
    return []


def handshake(registry: Any, first: dict) -> tuple[list[str], list[str], list[dict], list[dict]]:
    """Сверяет манифест клиента с реестром: capabilities, вердикты и уведомления.

    Без манифеста (старый клиент) ничего не фильтруется: протокол 1, вердиктов нет.
    """
    handlers = list(first.get("handlers", []))
    events = list(first.get("events", []))
    modules = first.get("modules") or []
    replies: list[dict] = []
    protocol = first.get("protocol")
    if protocol is not None:
        try:
            got = int(protocol)
        except (TypeError, ValueError):
            got = None
        if got != compat.PROTOCOL:
            text = f"протокол клиента {protocol}, сервер ждёт {compat.PROTOCOL}"
            log.warning("рукопожатие: %s", text)
            replies.append(
                {"type": "notify", "notice": Notice("warning", "modules", text).as_dict()}
            )
    if registry is None or not modules:
        return handlers, events, [], replies
    verdicts = compat.verdicts(modules, registry.manifests(), registry.requirement_ranges())
    good = compat.accepted(verdicts)
    handlers = [module_id for module_id in handlers if module_id in good]
    events = [module_id for module_id in events if module_id in good]
    problems = [item for item in verdicts if item.get("status") != "ok"]
    if problems:
        text = "модули не совпали: " + ", ".join(
            f"{item['id']} ({item['status']})" for item in problems
        )
        log.warning("рукопожатие: %s", text)
        replies.append({"type": "notify", "notice": Notice("warning", "modules", text).as_dict()})
    else:
        log.info("рукопожатие: модули совпали (%d)", len(verdicts))
    return handlers, events, verdicts, replies


def create_app(transport: Any, hub: LinkHub | None = None, registry: Any = None) -> FastAPI:
    hub = hub or LinkHub(transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        hub.start()
        yield
        await hub.stop()

    app = FastAPI(title="Dota data server", lifespan=lifespan)

    @app.post("/sessions")
    async def create_session(body: SessionIn) -> dict:
        await transport.push_command(
            {
                "kind": "register",
                "session_id": body.session_id,
                "events": body.events,
                "handlers": body.handlers,
                "cases": body.cases,
            }
        )
        return {"session_id": body.session_id, "token": body.session_id}

    @app.post("/events")
    async def push_event(body: EventIn) -> dict:
        await transport.push_event(body.model_dump())
        return {"accepted": True}

    @app.post("/capture")
    async def capture(body: CaptureIn) -> dict:
        await transport.push_command(
            {"kind": "activate_case", "session_id": body.session_id, "case": "capture"}
        )
        return {"accepted": True}

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    @app.websocket("/link")
    async def link(websocket: WebSocket) -> None:
        await websocket.accept()
        session_id: str | None = None
        sender: asyncio.Task | None = None
        queue: asyncio.Queue | None = None
        try:
            first = await websocket.receive_json()
            if first.get("type") != "register":
                await websocket.close(code=1008)
                return
            session_id = first["session_id"]
            handlers, events, verdicts, replies = handshake(registry, first)
            queue = hub.attach(session_id)
            sender = asyncio.create_task(_send(websocket, queue), name=f"ws:{session_id}")
            await websocket.send_json(
                jsonable(
                    {
                        "type": "registered",
                        "protocol": compat.PROTOCOL,
                        "server": registry.manifests() if registry is not None else [],
                        "verdicts": verdicts,
                    }
                )
            )
            for reply in replies:
                await websocket.send_json(jsonable(reply))
            await transport.push_command(
                {
                    "kind": "register",
                    "session_id": session_id,
                    "events": events,
                    "handlers": handlers,
                    "cases": first.get("cases", ["gank"]),
                    "modules": first.get("modules", []),
                }
            )
            while True:
                message = await websocket.receive_json()
                for reply in await _handle(transport, session_id, message, registry):
                    await websocket.send_json(jsonable(reply))
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("линк сессии %s упал", session_id)
        finally:
            if sender is not None:
                sender.cancel()
            if session_id is not None:
                hub.detach(session_id, queue)

    return app
