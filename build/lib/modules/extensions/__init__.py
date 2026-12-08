"""Тестовые расширения и модули-расширения в отдельных каталогах.

Цепочка `probe_tick → probe_echo → probe_chain → probe_health → probe_summary`
подключается кейсом `probe`, а распознавание героев — каталогом
`modules/extensions/hero_guess/` и кейсом `heroes`. Всё включается `DOTA_EXTENSIONS=1`
на обеих сторонах. Как это устроено и что проверяет каждое звено —
`requirements/modules.md` § 10–11; порядок внедрения —
`requirements/architecture/03_extension.md`.

Каталог явный, как и `MODULES`: новый файл добавляется одной строкой сюда, старые
модули и ядро не меняются.
"""
from __future__ import annotations

from . import hero_guess, probe_chain, probe_echo, probe_health, probe_summary, probe_tick

FILES = (
    hero_guess,
    probe_tick,
    probe_echo,
    probe_chain,
    probe_health,
    probe_summary,
)

CASES: dict[str, frozenset[str]] = {
    "probe": frozenset(
        {"probe_tick", "probe_echo", "probe_chain", "probe_health", "probe_summary"}
    ),
    "heroes": frozenset({"screen", "hero_guess"}),
}
