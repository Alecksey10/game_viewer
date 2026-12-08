"""Захват экрана: порт `Capture`, который не знает, кто и зачем его позвал."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    png: bytes


class Capture(Protocol):
    def grab(self, region: Mapping[str, Any] | None = None) -> Frame: ...
