"""`screen` — периодический полный снимок экрана.

Выход `{image, width, height}`, период задаёт TTL; один кадр для всех выводов —
`requirements/modules.md` § 2.
"""
from __future__ import annotations

import base64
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
        ttl=1.0,
        latency="network",
    ),
    parse=parse,
)


class Handler:
    id = "screen"

    def __init__(self, capture) -> None:
        self._capture = capture

    def run(self, params: Mapping[str, Any] | None = None):
        return self._capture.grab((params or {}).get("region"))
