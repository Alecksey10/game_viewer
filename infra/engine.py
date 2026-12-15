"""Цикл engine: команды, события, ответы и уведомления о новых значениях.

Уведомление — вывод анализа, а не факт клиента; один и тот же уровень и текст
подряд не отправляются. Правила и формат — `requirements/client_ui.md` § 1–2.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from typing import Any, Callable, Mapping

from core import Notice, jsonable

log = logging.getLogger(__name__)


Rule = Callable[[Any], Any]


def make_on_value(transport, rules: Mapping[str, Rule] | None = None):
    if rules is None:
        from server.notices import build_rules

        rules = build_rules()
    sent: dict[tuple[str, str], set[tuple[str, str, str]]] = {}

    def on_value(session_id: str, module_id: str, view) -> None:
        rule = rules.get(module_id)
        res = rule(view.value) if rule is not None else None
        raw_list = []
        if res is not None:
            if isinstance(res, (list, tuple)):
                raw_list = [n for n in res if isinstance(n, Notice)]
            elif isinstance(res, Notice):
                raw_list = [res]

        key = (session_id, module_id)
        current_sent = sent.get(key, set())
        notices_to_pub = []
        new_sent = set()
        for n in raw_list:
            n_replaced = replace(n, at=view.at)
            sig = (n_replaced.level, n_replaced.text, str(n_replaced.data.get("dedup_key", "")))
            new_sent.add(sig)
            if sig not in current_sent:
                notices_to_pub.append(n_replaced)

        if not raw_list:
            sent.pop(key, None)
        else:
            sent[key] = new_sent
        
        async def publish() -> None:
            await transport.push_value(
                {
                    "kind": "value",
                    "session_id": session_id,
                    "id": module_id,
                    "payload": jsonable(view.value),
                    "at": view.at,
                }
            )
            for notice in notices_to_pub:
                await transport.push_value(
                    {"kind": "notify", "session_id": session_id, "notice": notice.as_dict()}
                )

        asyncio.create_task(publish())

    return on_value


def make_on_expire(transport):
    """Значение истекло: клиент убирает карточку, а не показывает старое вечно."""

    def on_expire(session_id: str, module_id: str) -> None:
        async def publish() -> None:
            await transport.push_value(
                {"kind": "expire", "session_id": session_id, "id": module_id}
            )

        asyncio.create_task(publish())

    return on_expire


async def run(transport, manager) -> None:
    async def commands() -> None:
        async for message in transport.commands():
            kind = message.get("kind")
            session_id = message.get("session_id")
            if kind == "register":
                manager.register(
                    session_id,
                    events=message.get("events", []),
                    handlers=message.get("handlers", []),
                    cases=message.get("cases", ["gank"]),
                )
            elif kind == "activate_case":
                manager.activate_case(session_id, message["case"])
            elif kind == "deactivate_case":
                manager.deactivate_case(session_id, message["case"])
            elif kind == "drop_session":
                manager.drop(session_id)

    async def events() -> None:
        async for message in transport.events():
            # регистрация и первое событие идут разными каналами: ждём сессию коротко
            for _ in range(50):
                if manager.get(message["session_id"]) is not None:
                    break
                await asyncio.sleep(0.02)
            manager.on_event(
                message["session_id"],
                int(message["seq"]),
                message["id"],
                message.get("payload"),
            )

    async def responses() -> None:
        async for message in transport.responses():
            manager.resolve_response(message)

    await asyncio.gather(commands(), events(), responses())
