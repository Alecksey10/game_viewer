"""Хендлер клиента: ответ на запрос сервера по `id` модуля.

Документация: `requirements/architecture/04_contracts.md` § 4.
"""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class Handler(Protocol):
    id: str

    def run(self, params: Mapping[str, Any] | None) -> Any: ...
