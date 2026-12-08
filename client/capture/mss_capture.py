"""Захват экрана через `mss`: популярный и кроссплатформенный; импорт ленивый.

Документация: `requirements/implementation_plan.md` § 1 (стек),
`requirements/architecture/04_contracts.md` § 4.
"""
from __future__ import annotations

from typing import Any, Mapping

from .base import Frame


class MssCapture:
    def __init__(self) -> None:
        self._sct = None
        self._tools = None

    def _ensure(self) -> None:
        if self._sct is not None:
            return
        import mss
        import mss.tools

        self._sct = mss.mss()
        self._tools = mss.tools

    def size(self) -> tuple[int, int]:
        """Размер основного монитора: регион часов считается под него."""
        self._ensure()
        monitor = self._sct.monitors[1]
        return monitor["width"], monitor["height"]

    def grab(self, region: Mapping[str, Any] | None = None) -> Frame:
        self._ensure()
        monitor = dict(region) if region is not None else self._sct.monitors[1]
        shot = self._sct.grab(monitor)
        png = self._tools.to_png(shot.rgb, shot.size)
        return Frame(shot.width, shot.height, png)
