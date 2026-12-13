"""`screen` — периодический полный снимок экрана.

Выход `{image, width, height}`, период задаёт TTL; один кадр для всех выводов —
`requirements/modules.md` § 2.

Локальные настройки клиента — `Handler.options`: `delay` (пауза перед
захватом) и `min_interval` (минимальный интервал между захватами). Это
оптимизация клиента: сервер о них не знает, контракт и хеш не меняются.
"""
from __future__ import annotations

import base64
import time
from typing import Any, Mapping

from core import Contract, define, shapes


def parse(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "image": base64.b64decode(payload["data"]),
        "width": int(payload["width"]),
        "height": int(payload["height"]),
    }


module = define(
    Contract(
        id="screen",
        kind="requested",
        version=1,
        needs=(),
        output=shapes.object_(
            image=shapes.bytes_(), width=shapes.integer(), height=shapes.integer()
        ),
        input=shapes.object_(
            data=shapes.string(), width=shapes.integer(), height=shapes.integer()
        ),
        ttl=1.0,
        latency="network",
    ),
    parse=parse,
)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "screen",
    "title": "Снимок экрана",
    "fields": [
        {"key": "width", "label": "Размер", "format": "size_hw"},
    ],
}


class Handler:
    id = "screen"
    #: умолчания локальных настроек; `client.json` → `modules.options.screen`
    options = {"delay": 0.0, "min_interval": 0.0}

    def __init__(self, capture, clock=None, sleep=None) -> None:
        self._capture = capture
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self.settings: dict[str, Any] = dict(self.options)
        self._last_at: float | None = None

    def run(self, params: Mapping[str, Any] | None = None):
        """Снимок с локальной паузой и темпом, затем кадр как обычно.

        `delay` — пауза перед захватом. `min_interval` — не снимать чаще, чем
        раз в столько секунд: если сервер попросил раньше, клиент дожидается
        остатка. Задержка должна укладываться в `request_timeout` сервера
        (по умолчанию 3 с), иначе запрос будет повторён.
        """
        delay = _seconds(self.settings.get("delay"))
        interval = _seconds(self.settings.get("min_interval"))
        if delay > 0:
            self._sleep(delay)
        if interval > 0 and self._last_at is not None:
            wait = interval - (self._clock() - self._last_at)
            if wait > 0:
                self._sleep(wait)
        self._last_at = self._clock()
        return self._capture.grab((params or {}).get("region"))


def _seconds(value: Any) -> float:
    """Настройка в секундах: мусор и отрицательные значения — без задержки."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if number > 0 else 0.0
