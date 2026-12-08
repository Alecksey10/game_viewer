"""Сборка реестра и сервисов: ядро плюс подключённые расширения.

Порядок и проверки: `requirements/architecture/04_contracts.md` § 2,
расширения: `requirements/architecture/03_extension.md`.
"""
from __future__ import annotations

from typing import Any, Iterable

from core import Registry

import modules
from services import (
    BarColorService,
    ColorRecognitionService,
    HeroRecognitionService,
    OcrService,
    PlayerRecognitionService,
    PositionRecognitionService,
)


def build_registry(extra: Iterable[Any] = ()) -> Registry:
    """Ядро и расширения в одном реестре: ядро о расширениях не знает."""
    registry = Registry()
    modules.register_all(registry, extra)
    return registry


def build_services(extra: Iterable[Any] = ()) -> dict[str, Any]:
    """Сервисы процесса и расширений: ядро о сервисах расширений не знает."""
    services: dict[str, Any] = {
        "ocr": OcrService(),
        "bar_colors": BarColorService(),
        "hero_recognition": HeroRecognitionService(),
        "color_recognition": ColorRecognitionService(),
        "player_recognition": PlayerRecognitionService(),
        "position_recognition": PositionRecognitionService(),
    }
    for file in extra:
        for name, factory in getattr(file, "services", {}).items():
            services[name] = factory(services) if callable(factory) else factory
    return services
