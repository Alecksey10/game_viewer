"""Сервис `hero_guess`: портреты верхней панели → герой, слот и сторона.

Модель читается один раз при первом снимке; нет модели — сервис не готов, и
модуль ничего не публикует, вместо этого печатает команду обучения. Путь к
модели меняется `DOTA_HERO_MODEL`; обучение — `train.py`.
"""
from __future__ import annotations

import io
import logging
import os
from pathlib import Path
from typing import Any, Mapping

from . import geometry
from .model import Model

log = logging.getLogger(__name__)

MODEL_ENV = "DOTA_HERO_MODEL"
DEFAULT_MODEL = Path(__file__).with_name("data") / "model.npz"


class HeroGuessService:
    def __init__(self, model_path: str | Path | None = None) -> None:
        self._path = Path(model_path or os.environ.get(MODEL_ENV) or DEFAULT_MODEL)
        self._model: Model | None = None
        self._failed = False

    @property
    def model_path(self) -> Path:
        return self._path

    @property
    def ready(self) -> bool:
        return self._load() is not None

    def _load(self) -> Model | None:
        if self._model is not None or self._failed:
            return self._model
        try:
            self._model = Model.load(self._path)
        except FileNotFoundError:
            log.warning(
                "`hero_guess`: нет модели %s; обучите: "
                "python -m modules.extensions.hero_guess.train --fetch",
                self._path,
            )
            self._failed = True
        except Exception:
            log.exception("`hero_guess`: модель %s не читается", self._path)
            self._failed = True
        return self._model

    def read(
        self,
        image: bytes,
        width: int,
        height: int,
        bars: list[Mapping[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """10 слотов по порядку; `hero` пуст, если портрет не опознан."""
        slots = geometry.slots(width, height, bars)
        model = self._load()
        if model is None:
            return [self._unknown(slot) for slot in slots]
        from PIL import Image

        base = Image.open(io.BytesIO(image)).convert("RGB")
        result = []
        for slot in slots:
            box = (
                slot["left"],
                slot["top"],
                slot["left"] + slot["width"],
                slot["top"] + slot["height"],
            )
            guess = model.guess(base.crop(box))
            result.append(
                {
                    "slot": slot["slot"],
                    "side": slot["side"],
                    "color": slot["color"],
                    "hero": guess["hero"],
                    "score": guess["score"],
                }
            )
        return result

    @staticmethod
    def _unknown(slot: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "slot": slot["slot"],
            "side": slot["side"],
            "color": slot["color"],
            "hero": "",
            "score": 0.0,
        }
