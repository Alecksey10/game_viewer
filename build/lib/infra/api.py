"""FastAPI-транспорт: регистрация, события, снимок и линк к клиенту."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from core import jsonable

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

    def detach(self, session_id: str) -> None:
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
            else:
                queue.put_nowait(
                    {"type": "value", "id": message["id"], "payload": message.get("payload")}
                )


async def _send(websocket: WebSocket, queue: asyncio.Queue) -> None:
    while True:
        # значения модулей содержат PNG-байты: в JSON они идут размером
        await websocket.send_json(jsonable(await queue.get()))


async def _handle(transport: Any, session_id: str, message: dict) -> None:
    kind = message.get("type")
    if kind == "event":
        await transport.push_event(
            {
                "session_id": session_id,
                "seq": int(message["seq"]),
                "id": message["id"],
                "payload": message.get("payload"),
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


def create_app(transport: Any, hub: LinkHub | None = None) -> FastAPI:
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
        try:
            first = await websocket.receive_json()
            if first.get("type") != "register":
                await websocket.close(code=1008)
                return
            session_id = first["session_id"]
            queue = hub.attach(session_id)
            sender = asyncio.create_task(_send(websocket, queue), name=f"ws:{session_id}")
            await transport.push_command(
                {
                    "kind": "register",
                    "session_id": session_id,
                    "events": first.get("events", []),
                    "handlers": first.get("handlers", []),
                    "cases": first.get("cases", ["gank"]),
                }
            )
            while True:
                message = await websocket.receive_json()
                await _handle(transport, session_id, message)
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("линк сессии %s упал", session_id)
        finally:
            if sender is not None:
                sender.cancel()
            if session_id is not None:
                hub.detach(session_id)

    return app
