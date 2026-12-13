"""`minimap` — снимок миникарты (левый верхний квадрат).

Выход `{image, width, height}`; регион и подписка — `requirements/modules.md` § 5.
"""
from __future__ import annotations

import base64
from typing import Any, Mapping

from core import Contract, define, shapes

MARGIN = 8


def region_for(width: int, height: int) -> dict[str, int]:
    """Левый верхний угол под размер экрана: квадрат около пятой части высоты."""
    size = min(320, max(160, height // 5))
    size = min(size, max(96, width // 4))
    return {"left": MARGIN, "top": MARGIN, "width": size, "height": size}


def parse(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "image": base64.b64decode(payload["data"]),
        "width": int(payload["width"]),
        "height": int(payload["height"]),
    }


module = define(
    Contract(
        id="minimap",
        kind="requested",
        version=1,
        needs=(),
        output=shapes.object_(
            image=shapes.bytes_(), width=shapes.integer(), height=shapes.integer()
        ),
        ttl=1.0,
        latency="network",
        params={"region": None},
    ),
    parse=parse,
)


class Handler:
    id = "minimap"

    def __init__(self, capture) -> None:
        self._capture = capture

    def _size(self) -> tuple[int, int]:
        size = getattr(self._capture, "size", None)
        if callable(size):
            return size()
        return (getattr(self._capture, "width", 1920), getattr(self._capture, "height", 1080))

    def run(self, params: Mapping[str, Any] | None = None):
        region = (params or {}).get("region")
        if region is not None:
            return self._capture.grab(region)
        width, height = self._size()
        return self._capture.grab(region_for(width, height))
