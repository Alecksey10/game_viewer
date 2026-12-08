"""Доска уведомлений клиента: приём, порядок, дедупликация.

Один стандарт для серверных и клиентских уведомлений: время ставит получатель,
подряд идущий повтор уровня и текста в окне `repeat_after` не дублируется.
Стандарт и отображение: `requirements/client_ui.md` § 1–3.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Any

from core import Notice


class NoticeBoard:
    def __init__(self, limit: int = 50, repeat_after: float = 5.0) -> None:
        self._items: deque[Notice] = deque(maxlen=limit)
        self._repeat_after = repeat_after

    def push(self, notice: Notice, now: float | None = None) -> Notice:
        """Ставит время получения и отбрасывает немедленный повтор."""
        moment = time.time() if now is None else now
        if notice.at <= 0.0:
            notice = Notice(notice.level, notice.source, notice.text, moment, notice.data)
        last = self._items[-1] if self._items else None
        if (
            last is not None
            and last.level == notice.level
            and last.source == notice.source
            and last.text == notice.text
            and notice.at - last.at < self._repeat_after
        ):
            return last
        self._items.append(notice)
        return notice

    def recent(self, limit: int | None = None) -> list[Notice]:
        items = list(self._items)
        return items if limit is None else items[-limit:]

    def texts(self) -> list[str]:
        return [notice.text for notice in self._items]

    def snapshot(self, limit: int = 20) -> list[dict[str, Any]]:
        return [notice.as_dict() for notice in self.recent(limit)]
