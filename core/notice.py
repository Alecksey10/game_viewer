"""Уведомление: один стандарт для сервера и клиента. Без I/O.

Формат, уровни и правила показа: `requirements/client_ui.md` § 1–2.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

LEVELS = ("info", "success", "warning", "alert")


@dataclass(frozen=True)
class Notice:
    level: str
    source: str
    text: str
    at: float = 0.0
    data: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.level not in LEVELS:
            object.__setattr__(self, "level", "info")
        object.__setattr__(self, "data", dict(self.data))

    def as_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "source": self.source,
            "text": self.text,
            "at": self.at,
            "data": dict(self.data),
        }

    @classmethod
    def parse(cls, payload: Any, source: str = "server", at: float = 0.0) -> "Notice":
        """Приводит к стандарту объект, строку или `{level, source, text, at, data}`."""
        if isinstance(payload, Notice):
            return payload
        if isinstance(payload, str):
            return cls("info", source, payload, at)
        if isinstance(payload, Mapping):
            try:
                moment = float(payload.get("at") or at)
            except (TypeError, ValueError):
                moment = at
            data = payload.get("data")
            return cls(
                str(payload.get("level") or "info"),
                str(payload.get("source") or source),
                str(payload.get("text") or ""),
                moment,
                dict(data) if isinstance(data, Mapping) else {},
            )
        return cls("info", source, str(payload), at)
