"""`hero_color_notes` — обратная связь клиента по цветам героев.

Значение присылает клиент: правки «герой → цвет» (`overrides`) и заказы на
переизвлечение (`refresh`, `"*"` — все). `rev` растёт с каждой правкой, чтобы
повтор одного и того же заказа срабатывал заново. `hero_colors` читает заметки
как обычный вход, поэтому правка сразу будит модуль.
Выход `{rev, overrides, refresh}`; правила — `requirements/modules.md` § 6.
"""
from __future__ import annotations

from core import Contract, define, shapes

ID = "hero_color_notes"
SOURCE = (ID, {"rev": 0, "overrides": {}, "refresh": []})

module = define(
    Contract(
        id=ID,
        kind="client",
        version=1,
        output=shapes.object_(
            rev=shapes.integer(),
            overrides=shapes.map_(shapes.string()),
            refresh=shapes.array_(shapes.string()),
        ),
        input=shapes.object_(
            rev=shapes.integer(),
            overrides=shapes.map_(shapes.string()),
            refresh=shapes.array_(shapes.string()),
        ),
        ttl="session",
        latency="network",
    )
)
