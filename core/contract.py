"""Контракт модуля: id, версия, вид, требования к другим модулям и форма значения.

Документация: `requirements/architecture/04_contracts.md` § 1 и § 3.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from . import shapes
from .shapes import Shape

ID_PATTERN = re.compile(r"[a-z][a-z0-9_]*")
KINDS = ("computed", "client", "requested")
LATENCIES = ("fast", "network", "compute")
NEED_PATTERN = re.compile(r"^\s*([a-z][a-z0-9_]*)\s*(?:(\d+)\s*\.\.\s*(\d*))?\s*$")


@dataclass(frozen=True)
class Need:
    """Требование к другому модулю: id и диапазон версий «от..до» включительно."""

    id: str
    since: int = 0
    until: int | None = None

    @classmethod
    def parse(cls, spec: str | "Need") -> "Need":
        return parse_need(spec)

    def accepts(self, version: int) -> bool:
        return version >= self.since and (self.until is None or version <= self.until)

    def __str__(self) -> str:
        if self.since == 0 and self.until is None:
            return self.id
        if self.until is None:
            return f"{self.id} {self.since}.."
        return f"{self.id} {self.since}..{self.until}"


def parse_need(spec: str | Need) -> Need:
    """Читает требование из человека-читаемой записи: «time», «time 1..2», «time 2..»."""
    if isinstance(spec, Need):
        return spec
    match = NEED_PATTERN.fullmatch(spec)
    if match is None:
        raise ValueError(f"требование {spec!r}: ожидалось «id» или «id 1..2»")
    module_id, since, until = match.groups()
    return Need(module_id, int(since or 0), int(until) if until else None)


@dataclass(frozen=True)
class Contract:
    """Проекция шапки модуля: что модуль даёт и какие модули ему нужны."""

    id: str
    kind: str
    output: Shape
    needs: tuple[Need | str, ...] = ()
    ttl: float | str = "session"
    latency: str = "fast"
    version: int = 1
    params: Mapping[str, Any] = field(default_factory=dict)
    uses: tuple[str, ...] = ()
    input: Shape | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "needs", tuple(parse_need(need) for need in self.needs))
        object.__setattr__(self, "params", dict(self.params))
        object.__setattr__(self, "uses", tuple(self.uses))

    def manifest(self) -> dict:
        """Проекция контракта для провода и GUI: без кода, с хешем интерфейса."""
        body = self._body()
        return {**body, "hash": self.hash()}

    def hash(self) -> str:
        """Хеш интерфейса: ловит «версию забыли поднять, а форму поменяли»."""
        text = json.dumps(self._body(), sort_keys=True, ensure_ascii=False, default=str)
        return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _body(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "version": self.version,
            "output": shapes.describe(self.output),
            "input": shapes.describe(self.input),
            "needs": [str(need) for need in self.needs],
            "ttl": self.ttl,
            "latency": self.latency,
            "params": dict(self.params),
            "uses": list(self.uses),
        }
