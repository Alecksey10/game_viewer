"""Сборка реестра и сервисов: ядро плюс подключённые расширения.

Порядок и проверки: `requirements/architecture/04_contracts.md` § 2,
расширения: `requirements/architecture/03_extension.md`. Сервисы собираются из
атрибута `services` пакетов модулей (`requirements/module_system.md` § 4).
"""
from __future__ import annotations

from typing import Any, Iterable

from core import Registry

import modules


def build_registry(extra: Iterable[Any] = ()) -> Registry:
    """Ядро и расширения в одном реестре: ядро о расширениях не знает."""
    registry = Registry()
    modules.register_all(registry, extra)
    return registry


def build_services(extra: Iterable[Any] = ()) -> dict[str, Any]:
    """Сервисы процесса и расширений: ядро о сервисах расширений не знает.

    Каждый пакет объявляет свои сервисы атрибутом `services`. Готовый экземпляр
    берётся как есть; фабрика `(services) -> instance` вызывается с уже
    собранными сервисами.
    """
    services: dict[str, Any] = {}
    for file in (*modules.MODULES, *extra):
        for name, factory in getattr(file, "services", {}).items():
            services[name] = factory(services) if callable(factory) else factory
    return services
