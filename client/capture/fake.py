"""Подставной захват: тесты без экрана и без mss.

Документация: `requirements/modules.md` § 2.
"""
from __future__ import annotations

from typing import Any, Mapping

from .base import Frame


class FakeCapture:
    def __init__(self, width: int = 4, height: int = 4) -> None:
        self.width = width
        self.height = height
        self.calls = 0
        self.last_region: Mapping[str, Any] | None = None

    def grab(self, region: Mapping[str, Any] | None = None) -> Frame:
        self.calls += 1
        self.last_region = region
        return Frame(self.width, self.height, b"png-stub")
