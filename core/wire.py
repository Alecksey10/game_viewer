"""Провод: значение модуля → JSON для WebSocket, Redis и GUI. Без I/O.

Значение `screen` — PNG-байты, а провод и GUI говорят на JSON. Поэтому байты
заменяются размером: снимок для GUI идёт отдельным маршрутом `/frame.png`, а не
в снимке состояния. Карты и списки обходятся рекурсивно, чтобы байты не остались
в глубине значения.

Документация: `requirements/architecture/04_contracts.md` § 7,
`requirements/client_ui.md` § 3.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def jsonable(value: Any) -> Any:
    """Байты — размером, карты и списки — рекурсивно, остальное — как есть."""
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} байт>"
    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return repr(value)
