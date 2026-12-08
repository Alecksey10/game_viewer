"""Тесты распознавания героев по верхней панели.

Геометрия слотов, обучение на синтетической галерее, отказ без модели и
публикация модулем. Устройство и метрики: `requirements/modules.md` § 11.
"""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import modules
import pytest
from core import Event, EventKind, Inbox
from PIL import Image, ImageDraw
from server.build import build_services

from modules.extensions import hero_guess as extension
from modules.extensions.hero_guess import geometry, model
from modules.extensions.hero_guess.service import HeroGuessService

SIZE = (1280, 720)


def art(kind: str) -> Image.Image:
    """Синтетический арт: белый прямоугольник в левой, средней или правой трети."""
    image = Image.new("RGB", (256, 144), (18, 18, 24))
    draw = ImageDraw.Draw(image)
    boxes = {
        "left": (20, 40, 70, 96),
        "middle": (103, 40, 153, 96),
        "right": (186, 40, 236, 96),
    }
    draw.rectangle(boxes[kind], fill=(240, 230, 210))
    return image


def png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def gallery(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    directory = tmp_path / "gallery"
    directory.mkdir()
    heroes = [
        {"name": "npc_dota_hero_alpha", "localized_name": "Alpha"},
        {"name": "npc_dota_hero_beta", "localized_name": "Beta"},
        {"name": "npc_dota_hero_gamma", "localized_name": "Gamma"},
    ]
    (directory / "heroes.json").write_text(json.dumps(heroes), "utf-8")
    for slug, kind in {"alpha": "left", "beta": "middle", "gamma": "right"}.items():
        art(kind).save(directory / f"{slug}.png")
    return directory, {"alpha": "Alpha", "beta": "Beta", "gamma": "Gamma"}


def trained(tmp_path: Path, **kwargs) -> tuple[Path, dict[str, str]]:
    directory, names = gallery(tmp_path)
    vectors, slugs = model.build(directory, names)
    path = model.save(tmp_path / "model.npz", vectors, slugs, names, **kwargs)
    return path, names


def screen(pasted: dict[int, str]) -> bytes:
    """Кадр 1280x720 с артами в указанных слотах (0–9)."""
    image = Image.new("RGB", SIZE, (0, 0, 0))
    for index, (number, kind) in enumerate(pasted.items()):
        slot = geometry.slots(*SIZE)[number]
        image.paste(
            art(kind).resize((slot["width"], slot["height"]), Image.LANCZOS),
            (slot["left"], slot["top"]),
        )
    return png(image)


def test_geometry_gives_ten_slots_with_sides():
    slots = geometry.slots(*SIZE)
    assert len(slots) == 10
    assert [slot["slot"] for slot in slots] == list(range(1, 11))
    assert [slot["side"] for slot in slots] == ["radiant"] * 5 + ["dire"] * 5
    first = slots[0]
    assert (first["left"], first["top"], first["width"], first["height"]) == (363, 4, 39, 22)
    assert first["left"] < slots[4]["left"] < slots[5]["left"] < slots[9]["left"]
    assert first["color"] == ""


def test_geometry_takes_strip_positions_and_colors():
    bars = [{"color": f"c{index}", "x": 100 + index * 40, "width": 39} for index in range(10)]
    slots = geometry.slots(*SIZE, bars)
    assert slots[3]["left"] == 220 and slots[3]["color"] == "c3"
    assert slots[5]["left"] == 300 and slots[5]["side"] == "dire"


def test_service_without_model_is_not_ready(tmp_path):
    service = HeroGuessService(tmp_path / "missing.npz")
    assert service.ready is False
    heroes = service.read(png(Image.new("RGB", SIZE)), *SIZE)
    assert len(heroes) == 10
    assert all(hero["hero"] == "" for hero in heroes)


def test_model_roundtrip_keeps_thresholds(tmp_path):
    path, _ = trained(tmp_path, threshold=0.7, margin=0.2)
    loaded = model.Model.load(path)
    assert loaded.threshold == pytest.approx(0.7)
    assert loaded.margin == pytest.approx(0.2)
    assert len(loaded.vectors) == 9  # три героя × три масштаба


def test_service_guesses_heroes_slots_and_sides(tmp_path):
    path, _ = trained(tmp_path)
    service = HeroGuessService(path)
    heroes = service.read(screen({0: "left", 5: "middle", 9: "right"}), *SIZE)
    assert [hero["hero"] for hero in heroes] == [
        "Alpha",
        "",
        "",
        "",
        "",
        "Beta",
        "",
        "",
        "",
        "Gamma",
    ]
    assert [hero["slot"] for hero in heroes] == list(range(1, 11))
    assert heroes[0]["side"] == "radiant" and heroes[5]["side"] == "dire"
    assert heroes[0]["score"] > 0.9
    assert heroes[1]["score"] < 0.55


def test_service_does_not_guess_on_blank_screen(tmp_path):
    path, _ = trained(tmp_path)
    service = HeroGuessService(path)
    heroes = service.read(png(Image.new("RGB", SIZE, (0, 0, 0))), *SIZE)
    assert all(hero["hero"] == "" for hero in heroes)


class HeapValue:
    def __init__(self, value, version: int = 1) -> None:
        self.value = value
        self.version = version


class NoBars:
    def read(self, image, region):
        return []


class FakeCtx:
    def __init__(self, values, services) -> None:
        self.values = values
        self.services = services
        self.published: list[dict] = []
        self.refreshed: list[str] = []

    def get(self, module_id):
        return self.values.get(module_id)

    def service(self, name):
        return self.services[name]

    def publish(self, value) -> None:
        self.published.append(value)

    def refresh(self, module_id) -> None:
        self.refreshed.append(module_id)

    def now(self) -> float:
        return 0.0


async def run_once(ctx: FakeCtx) -> None:
    inbox = Inbox()
    inbox.push(Event(EventKind.UPDATE, "screen"))
    inbox.close()
    await extension.module.run(inbox, ctx)


def test_module_publishes_heroes_and_asks_new_frame_on_unknown(tmp_path):
    path, _ = trained(tmp_path)
    service = HeroGuessService(path)
    services = {"hero_guess": service, "bar_colors": NoBars()}

    ctx = FakeCtx(
        {"screen": HeapValue({"image": screen({0: "left", 9: "right"}), "width": SIZE[0], "height": SIZE[1]})},
        services,
    )
    asyncio.run(run_once(ctx))
    assert len(ctx.published) == 1
    value = ctx.published[0]
    assert [hero["hero"] for hero in value["heroes"]] == ["Alpha", "Gamma"]
    assert value["heroes"][1]["slot"] == 10 and value["heroes"][1]["side"] == "dire"
    assert value["unknown"] == [2, 3, 4, 5, 6, 7, 8, 9]
    assert 0.9 < value["confidence"] <= 1.0
    assert ctx.refreshed == []

    blank = FakeCtx(
        {"screen": HeapValue({"image": png(Image.new("RGB", SIZE)), "width": SIZE[0], "height": SIZE[1]})},
        services,
    )
    asyncio.run(run_once(blank))
    assert blank.published == []
    assert blank.refreshed == ["screen"]


def test_extension_brings_its_service():
    extras = modules.extension_files()
    assert "hero_guess" in build_services(extras)
    assert "hero_guess" not in build_services()
