"""Состояние клиента: значения, уведомления, статус и последний снимок.

Уведомления — один стандарт (`core.Notice`); байты в снимке состояния заменяются
размером, сам снимок отдаётся маршрутом `/frame.png`.
Стандарт и отображение: `requirements/client_ui.md` § 1–3.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from core import Notice, compat, jsonable

from .notifications import NoticeBoard

log = logging.getLogger(__name__)


@dataclass
class ClientState:
    values: dict[str, Any] = field(default_factory=dict)
    notices: NoticeBoard = field(default_factory=NoticeBoard)
    status: str = "offline"
    image: bytes | None = None
    ready: dict[str, dict] = field(default_factory=dict)
    modules: dict = field(
        default_factory=lambda: {"server": [], "verdicts": [], "checked_at": None}
    )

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

    def set_ready(
        self, module_id: str, at: float | None = None, dependents: Any = None
    ) -> None:
        """Шина сообщила, что модуль актуализировал данные.

        `dependents` — модули, которые сервер разбудит этим значением: клиенту
        полезно видеть, чьи карточки вот-вот обновятся.
        """
        self.ready[module_id] = {
            "at": float(at) if at is not None else time.time(),
            "dependents": list(dependents or []),
        }
        self._publish()

    def set_modules(
        self,
        server: list | None,
        verdicts: list | None,
        protocol: Any = None,
        policy: str = "warn",
    ) -> list[str]:
        """Рукопожатие: манифест сервера, вердикты и версия протокола.

        Возвращает тексты расхождений: `strict` в `modules.policy` останавливает
        клиент по этому списку, `ignore` молча принимает их.
        """
        self.modules = {
            "server": list(server or []),
            "verdicts": list(verdicts or []),
            "checked_at": time.time(),
        }
        problems = [item for item in self.modules["verdicts"] if item.get("status") != "ok"]
        notes = []
        if protocol is not None:
            try:
                got = int(protocol)
            except (TypeError, ValueError):
                got = None
            if got != compat.PROTOCOL:
                notes.append(f"протокол клиента {compat.PROTOCOL}, сервер {protocol}")
        if problems:
            notes.append(
                "модули не совпали: "
                + ", ".join(f"{item['id']} ({item['status']})" for item in problems)
            )
        if notes:
            text = "; ".join(notes)
            if policy == "ignore":
                log.debug("рукопожатие: %s", text)
                self._publish()
            else:
                log.warning("рукопожатие: %s", text)
                self.notify("warning", "modules", text, verdicts=self.modules["verdicts"])
        elif self.modules["verdicts"]:
            text = f"модули совпали: {len(self.modules['verdicts'])}"
            log.info("рукопожатие: %s", text)
            self.notify("success", "modules", text, verdicts=self.modules["verdicts"])
        else:
            self._publish()
        return notes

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
            "modules": self.modules,
            "ready": self.ready,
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
