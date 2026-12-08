"""Порты ядра: то, что ядру нужно от внешнего мира, без знания о нём.

Документация: `requirements/architecture/04_contracts.md` § 4.
"""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class ClientLink(Protocol):
    """Линк к клиенту: запрос разового факта у его хендлера."""

    async def request(self, module_id: str, params: Mapping[str, Any] | None = None) -> Any: ...
