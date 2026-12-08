"""Формы значений. Только stdlib, без I/O."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping


class ShapeError(ValueError):
    """Значение не соответствует объявленной форме."""


@dataclass(frozen=True)
class Shape:
    name: str
    accepts: Callable[[Any], bool]
    fields: Mapping[str, "Shape"] | None = None
    element: "Shape" | None = None

    def validate(self, value: Any, path: str = "value") -> None:
        if not self.accepts(value):
            raise ShapeError(f"{path}: ожидалась форма {self.name}, получено {type(value).__name__}")
        if self.fields is not None:
            for key, shape in self.fields.items():
                if key not in value:
                    raise ShapeError(f"{path}.{key}: поле отсутствует")
                shape.validate(value[key], f"{path}.{key}")
        if self.element is not None:
            if isinstance(value, Mapping):
                for key, item in value.items():
                    self.element.validate(item, f"{path}[{key!r}]")
            else:
                for index, item in enumerate(value):
                    self.element.validate(item, f"{path}[{index}]")


def any_() -> Shape:
    return Shape("any", lambda value: True)


def number() -> Shape:
    return Shape("number", lambda value: isinstance(value, (int, float)) and not isinstance(value, bool))


def integer() -> Shape:
    return Shape("integer", lambda value: isinstance(value, int) and not isinstance(value, bool))


def string() -> Shape:
    return Shape("string", lambda value: isinstance(value, str))


def boolean() -> Shape:
    return Shape("boolean", lambda value: isinstance(value, bool))


def bytes_() -> Shape:
    return Shape("bytes", lambda value: isinstance(value, (bytes, bytearray)))


def object_(**fields: Shape) -> Shape:
    return Shape("object", lambda value: isinstance(value, Mapping), fields=dict(fields))


def map_(element: Shape) -> Shape:
    return Shape(f"map<{element.name}>", lambda value: isinstance(value, Mapping), element=element)


def array_(element: Shape) -> Shape:
    return Shape(
        f"array<{element.name}>",
        lambda value: isinstance(value, (list, tuple)),
        element=element,
    )
