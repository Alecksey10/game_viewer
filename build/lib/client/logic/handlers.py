"""Хендлер клиента: ответ на запрос сервера по `id` модуля."""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class Handler(Protocol):
    id: str

    def run(self, params: Mapping[str, Any] | None) -> Any: ...
