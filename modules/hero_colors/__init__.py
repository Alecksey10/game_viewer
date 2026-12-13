"""`hero_colors` — цвета уже определённых героев по снимку.

Цвет определяется один раз и дальше не пересчитывается на каждом кадре, поэтому
обратная связь клиента (`hero_color_notes`) важнее кадра: `overrides` — ручная
правка, `refresh` — заказ переизвлечь героя (или `"*"` — всех). После заказа
модуль не перечитывает кадр, на котором ошибся, а просит новый и ждёт его.
Выход `{colors: {герой: цвет}}`; источник — `requirements/modules.md` § 6.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core import Contract, EventKind, define, shapes

from .service import ColorRecognitionService

services = {"color_recognition": ColorRecognitionService()}


async def run(inbox, ctx) -> None:
    colors: dict[str, str] = {}
    pending: dict[str, int] = {}
    applied = 0
    asked_for: int | None = None
    published: dict[str, str] = {}

    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        source = ctx.get("screen")
        heroes = ctx.get("heroes")
        if source is None or heroes is None:
            continue
        applied = _apply_notes(ctx, colors, pending, applied, source.version)
        names = [name for name in heroes.value["heroes"] if name not in colors]
        wanted = [name for name in names if pending.get(name, -1) < source.version]
        if wanted:
            recognized = ctx.service("color_recognition").recognize(source.value["image"])
            for name in wanted:
                color = recognized.get(name)
                if color:
                    colors[name] = color
                    pending.pop(name, None)
            missing = [name for name in heroes.value["heroes"] if name not in colors]
            if missing and source.version != asked_for:
                asked_for = source.version
                ctx.refresh("screen")
        current = {name: colors[name] for name in heroes.value["heroes"] if name in colors}
        if current != published:
            ctx.publish({"colors": current})
            published = current


def _apply_notes(
    ctx, colors: dict[str, str], pending: dict[str, int], applied: int, version: int
) -> int:
    """Правки и заказы клиента: правка сильнее кадра, переизвлечение ждёт новый кадр."""
    notes = ctx.get("hero_color_notes")
    if notes is None or notes.value.get("rev", 0) == applied:
        return applied
    data = notes.value
    for hero, color in (data.get("overrides") or {}).items():
        colors[hero] = color
        pending.pop(hero, None)
    refresh = list(data.get("refresh") or [])
    if refresh:
        targets = list(colors) if "*" in refresh else refresh
        for hero in targets:
            colors.pop(hero, None)
            pending[hero] = version
        ctx.refresh("screen")
    return int(data.get("rev", 0))


module = define(
    Contract(
        id="hero_colors",
        kind="computed",
        version=1,
        needs=("heroes 1..1", "screen 1..1", "hero_color_notes 1..1"),
        output=shapes.object_(colors=shapes.map_(shapes.string())),
        ttl="session",
        latency="compute",
        uses=("color_recognition",),
    ),
    run,
)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
def _heroes_count(value: Any) -> str:
    return str(len(value)) if isinstance(value, Mapping) else "0"


def _heroes_map(value: Any) -> str:
    if isinstance(value, Mapping):
        return ", ".join(f"{hero}={color}" for hero, color in value.items())
    return ""


CARD_SCHEMA = {
    "module_id": "hero_colors",
    "title": "Цвета героев (снимок)",
    "fields": [
        {"key": "colors", "label": "Героев", "format": "count"},
        {"key": "colors", "label": "Карта", "format": "map"},
    ],
    "formatters": {"count": _heroes_count, "map": _heroes_map},
}
