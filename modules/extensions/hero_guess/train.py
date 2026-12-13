"""Обучение `hero_guess`: галерея артов плюс размеченные снимки.

Запуск: `python -m modules.extensions.hero_guess.train --fetch`.
Формат разметки, метрики и ограничения — `README.md`; раздел документации —
`requirements/modules.md` § 11.
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from . import gallery as gallery_mod
from . import geometry, model

DATA = Path(__file__).with_name("data")


def load_dataset(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text("utf-8"))
    images = list(data.get("images", []))
    if not images:
        raise SystemExit(f"{path}: пустой список images")
    return images


def aliases(names: dict[str, str]) -> dict[str, str]:
    """Имя героя или slug в нижнем регистре → slug."""
    table: dict[str, str] = {}
    for slug, name in names.items():
        table[slug.lower()] = slug
        table[name.lower()] = slug
    return table


def read_bars(image: Image.Image):
    """Полоски цвета через сервис ядра: те же слоты, что у модуля в работе."""
    try:
        from modules.player_colors.service import BarColorService
    except Exception:
        return None
    width, height = image.size
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    region = {
        "left": int(width * 0.25),
        "top": 0,
        "width": max(16, int(width * 0.5)),
        "height": max(2, int(height * 0.006)),
    }
    return BarColorService().read(buffer.getvalue(), region)


def slot_tiles(image: Image.Image) -> list[Image.Image]:
    base = image.convert("RGB")
    return [
        base.crop(
            (
                slot["left"],
                slot["top"],
                slot["left"] + slot["width"],
                slot["top"] + slot["height"],
            )
        )
        for slot in geometry.slots(*base.size, bars=read_bars(base))
    ]


def labelled(dataset: list[dict], names: dict[str, str]):
    table = aliases(names)
    result = []
    for entry in dataset:
        path = Path(entry["path"])
        slots = [str(item) for item in entry.get("slots", [])]
        if len(slots) != 10:
            raise SystemExit(f"{path}: нужно 10 слотов, а не {len(slots)}")
        unknown = [name for name in slots if name.lower() not in table]
        if unknown:
            raise SystemExit(f"{path}: неизвестные герои {unknown}")
        image = Image.open(path).convert("RGB")
        result.append((path, image, [table[name.lower()] for name in slots]))
    return result


def evaluate(bank: model.Model, entries) -> dict:
    correct = total = 0
    errors: list[dict] = []
    for path, image, slots in entries:
        for number, (tile, slug) in enumerate(zip(slot_tiles(image), slots), start=1):
            guess = bank.guess(tile)
            total += 1
            if guess["slug"] == slug:
                correct += 1
            else:
                errors.append(
                    {
                        "image": str(path),
                        "slot": number,
                        "expected": slug,
                        "got": guess["slug"] or "?",
                        "score": guess["score"],
                    }
                )
    return {"total": total, "correct": correct, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Обучение модели распознавания героев по верхней панели Dota 2."
    )
    parser.add_argument("--gallery", default=str(DATA / "gallery"))
    parser.add_argument("--model", default=str(DATA / "model.npz"))
    parser.add_argument("--dataset", default=None, help="JSON с размеченными снимками")
    parser.add_argument("--fetch", action="store_true", help="скачать арты и список героев")
    parser.add_argument("--threshold", type=float, default=model.DEFAULT_THRESHOLD)
    parser.add_argument("--margin", type=float, default=model.DEFAULT_MARGIN)
    args = parser.parse_args(argv)

    names = gallery_mod.ensure(args.gallery, fetch=args.fetch)
    vectors, slugs = model.build(args.gallery, names)
    gallery_bank = model.Model(vectors, np.array(slugs), np.array([names[s] for s in slugs]))
    print(f"галерея: {len(names)} героев, {len(slugs)} векторов")

    extra: list[tuple[str, Image.Image]] = []
    if args.dataset:
        entries = labelled(load_dataset(args.dataset), names)
        report = evaluate(gallery_bank, entries)
        print(f"размеченные снимки: {len(entries)}, слотов: {report['total']}")
        if report["total"]:
            share = report["correct"] / report["total"]
            print(f"точность на размеченных: {report['correct']}/{report['total']} = {share:.3f}")
            for row in report["errors"][:10]:
                print(
                    f"  ошибка: {row['image']} слот {row['slot']}: "
                    f"{row['expected']} → {row['got']} ({row['score']})"
                )
        for _, image, slots in entries:
            for tile, slug in zip(slot_tiles(image), slots):
                extra.append((slug, tile))
        print(f"добавлено размеченных портретов: {len(extra)}")

    vectors, slugs = model.build(args.gallery, names, extra)
    path = model.save(args.model, vectors, slugs, names, args.threshold, args.margin)
    print(
        f"модель: {path} ({path.stat().st_size / 1e6:.1f} МБ, "
        f"порог {args.threshold}, отрыв {args.margin})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
