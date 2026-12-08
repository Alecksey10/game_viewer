"""Состояние клиента: значения, уведомления, статус и последний снимок.

Уведомления — один стандарт (`core.Notice`); байты в снимке состояния заменяются
размером, сам снимок отдаётся маршрутом `/frame.png`.
Стандарт и отображение: `requirements/client_ui.md` § 1–3.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from core import Notice, jsonable

from .notifications import NoticeBoard


@dataclass
class ClientState:
    values: dict[str, Any] = field(default_factory=dict)
    notices: NoticeBoard = field(default_factory=NoticeBoard)
    status: str = "offline"
    image: bytes | None = None

    def __post_init__(self) -> None:
        self._subscribers: dict[int, asyncio.Queue] = {}
        self._next_subscriber = 0

    @property
    def notifications(self) -> list[str]:
        """Тексты уведомлений: короткая форма для логов и проверок."""
        return self.notices.texts()

    def set_status(self, status: str) -> None:
        self.status = status
        self._publish()

    def notify(self, level: str, source: str, text: str, **data: Any) -> Notice:
        """Клиентское уведомление по тому же стандарту, что и серверное."""
        notice = self.notices.push(Notice(level, source, text, data=data))
        self._publish()
        return notice

    def add_notification(self, text: str) -> None:
        self.notify("info", "client", text)

    def accept_notice(self, message: Mapping[str, Any]) -> Notice:
        """Принимает серверное `{type: notify, notice}`; строку тоже понимает."""
        notice = Notice.parse(message.get("notice", message), source="server")
        return self.notify(notice.level, notice.source, notice.text, **dict(notice.data))

    def set_value(self, module_id: str, payload: Any) -> None:
        self.values[module_id] = payload
        if module_id == "screen" and isinstance(payload, Mapping):
            image = payload.get("image")
            if isinstance(image, (bytes, bytearray)):
                self.image = bytes(image)
        self._publish()

    def drop_value(self, module_id: str) -> None:
        """Значение истекло: карточка убирается, а не остаётся последней навсегда."""
        if self.values.pop(module_id, None) is None:
            return
        self._publish()

    def snapshot(self) -> dict:
        return {
            "status": self.status,
            "values": {key: jsonable(value) for key, value in self.values.items()},
            "notifications": self.notices.snapshot(),
        }

    def subscribe(self) -> asyncio.Queue:
        self._next_subscriber += 1
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers[self._next_subscriber] = queue
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        for key, value in list(self._subscribers.items()):
            if value is queue:
                del self._subscribers[key]

    def _publish(self) -> None:
        snapshot = self.snapshot()
        for queue in list(self._subscribers.values()):
            queue.put_nowait(snapshot)
