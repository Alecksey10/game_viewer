"""Модель `hero_guess`: банк нормированных векторов и ближайший сосед.

Признак — сам портрет, уменьшенный до 40x24 и нормированный по средней яркости:
косинус не зависит от общей яркости и контраста HUD. Каждому герою принадлежит
несколько векторов (центр арта на 100%, 92% и 84%), потому что HUD обрезает
арт чуть теснее. Пороги и проверка — `README.md`, `requirements/modules.md` § 11.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
from PIL import Image

SIZE = (40, 24)
ZOOMS = (1.0, 0.92, 0.84)
DEFAULT_THRESHOLD = 0.55
DEFAULT_MARGIN = 0.05


def vector(image: Image.Image) -> np.ndarray:
    """Вектор портрета: яркость убрана, длина нормирована."""
    tile = image.convert("RGB").resize(SIZE, Image.BILINEAR)
    data = np.asarray(tile, dtype=np.float32)
    data -= data.mean()
    norm = float(np.linalg.norm(data))
    return (data / norm if norm > 1e-6 else data).ravel()


def crop(image: Image.Image, zoom: float) -> Image.Image:
    """Центральный кроп арта: HUD показывает не весь кадр, а его середину."""
    width, height = image.size
    left = round(width * (1 - zoom) / 2)
    top = round(height * (1 - zoom) / 2)
    return image.crop((left, top, round(left + width * zoom), round(top + height * zoom)))


def build(
    gallery: Path | str, names: dict[str, str], extra: Sequence[tuple[str, Image.Image]] = ()
) -> tuple[np.ndarray, list[str]]:
    """Банк векторов: по три на героя из галереи плюс размеченные портреты."""
    gallery = Path(gallery)
    vectors: list[np.ndarray] = []
    slugs: list[str] = []
    for slug in sorted(names):
        art = Image.open(gallery / f"{slug}.png")
        for zoom in ZOOMS:
            vectors.append(vector(crop(art, zoom)))
            slugs.append(slug)
    for slug, image in extra:
        vectors.append(vector(image))
        slugs.append(slug)
    return np.stack(vectors), slugs


def save(
    path: Path | str,
    vectors: np.ndarray,
    slugs: Iterable[str],
    names: dict[str, str],
    threshold: float = DEFAULT_THRESHOLD,
    margin: float = DEFAULT_MARGIN,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    slugs = list(slugs)
    np.savez_compressed(
        path,
        vectors=vectors.astype(np.float32),
        slugs=np.array(slugs, dtype="U32"),
        names=np.array([names[slug] for slug in slugs], dtype="U48"),
        threshold=np.float32(threshold),
        margin=np.float32(margin),
    )
    return path


@dataclass
class Model:
    vectors: np.ndarray
    slugs: np.ndarray
    names: np.ndarray
    threshold: float = DEFAULT_THRESHOLD
    margin: float = DEFAULT_MARGIN

    @classmethod
    def load(cls, path: Path | str) -> "Model":
        with np.load(path, allow_pickle=False) as data:
            return cls(
                vectors=data["vectors"],
                slugs=data["slugs"],
                names=data["names"],
                threshold=float(data["threshold"]),
                margin=float(data["margin"]),
            )

    def guess(self, image: Image.Image) -> dict[str, object]:
        """Лучший герой слота; ниже порога или вровень со вторым — пусто."""
        scores = self.vectors @ vector(image)
        unique, inverse = np.unique(self.slugs, return_inverse=True)
        per = np.full(unique.size, -1.0, dtype=np.float32)
        np.maximum.at(per, inverse, scores)
        order = np.argsort(-per)
        best = float(per[order[0]])
        runner = float(per[order[1]]) if order.size > 1 else -1.0
        if best < self.threshold or best - runner < self.margin:
            return {"hero": "", "slug": "", "score": round(best, 3)}
        slug = str(unique[order[0]])
        localized = dict(zip(self.slugs.tolist(), self.names.tolist()))
        return {"hero": localized.get(slug, slug), "slug": slug, "score": round(best, 3)}
