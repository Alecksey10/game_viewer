"""Тесты периодических снимков: время и цвета героев из `static/`, отказ и повтор.

Первый блок проверяет извлечение на настоящих снимках: время часов HUD и полоски
цветов героев верхней панели. Второй — поведение при отказе: если со снимка не
извлекается время или цвета, сервер просит у клиента новый кадр, а значение в
общей куче заменяется, а не остаётся старым или дублируется.
"""
from __future__ import annotations

import asyncio
import io
import time
from pathlib import Path

import modules
from client.capture.base import Frame
from modules.clock.service import OcrService
from modules.player_colors.service import BarColorService
from client.logic.core import encode_payload
from server.build import build_registry, build_services
from server.cases import CASES
from server.sessions import SessionManager

STATIC = Path(__file__).resolve().parent.parent / "static"

PLAYER_COLORS = [
    "blue",
    "teal",
    "purple",
    "yellow",
    "orange",
    "pink",
    "olive",
    "cyan",
    "green",
    "brown",
]

# Снимок → (время на часах, цвета героев в порядке слотов).
PHOTOS = {
    "photo_2026-12-05_13-07-22.jpg": ("00:07", ["blue"]),
    "photo_2026-12-05_13-07-36.jpg": ("00:53", PLAYER_COLORS),
    "photo_2026-12-05_13-07-40.jpg": ("01:02", PLAYER_COLORS),
    "photo_2026-12-05_13-07-43.jpg": ("01:36", PLAYER_COLORS),
}


def load(name: str) -> bytes:
    return (STATIC / name).read_bytes()


def photo(name: str):
    from PIL import Image

    return Image.open(STATIC / name).convert("RGB")


def blackout(image, region: dict):
    """Тот же кадр, но HUD на месте региона закрыт: извлекать нечего."""
    from PIL import ImageDraw

    copy = image.copy()
    left, top = int(region["left"]), int(region["top"])
    ImageDraw.Draw(copy).rectangle(
        [left, top, left + int(region["width"]) - 1, top + int(region["height"]) - 1],
        fill=(0, 0, 0),
    )
    return copy


class ScriptedCapture:
    """Кадры по сценарию: клиент отдаёт следующий снимок на каждый запрос."""

    def __init__(self, frames) -> None:
        self.frames = [frame.copy() for frame in frames]
        self.calls = 0

    def size(self):
        return self.frames[0].size

    def grab(self, region=None):
        image = self.frames[min(self.calls, len(self.frames) - 1)].copy()
        self.calls += 1
        if region is not None:
            left, top = int(region["left"]), int(region["top"])
            image = image.crop(
                (left, top, left + int(region["width"]), top + int(region["height"]))
            )
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return Frame(image.width, image.height, buffer.getvalue())


class ClientLink:
    """Клиентская сторона: те же хендлеры модулей, что и у настоящего клиента."""

    def __init__(self, capture) -> None:
        self.capture = capture
        self.handlers = {handler.id: handler for handler in modules.client_handlers(capture)}
        self.requests: list[str] = []
        self.at: list[float] = []

    async def request(self, module_id, params=None):
        self.requests.append(module_id)
        self.at.append(time.monotonic())
        return encode_payload(self.handlers[module_id].run(params))


async def wait_for(predicate, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.02)
    return predicate()


def session(capture, cases=("screenshot",)):
    link = ClientLink(capture)
    manager = SessionManager(
        build_registry(),
        CASES,
        link_factory=lambda session_id: link,
        services=build_services(),
        runtime_options={"request_backoff": 0.01},
    )
    manager.register("s1", handlers={"screen", "minimap"}, cases=cases)
    return manager, link


def test_hud_clock_from_every_static_screenshot():
    ocr = OcrService()
    for name, (expected, _) in PHOTOS.items():
        from PIL import Image

        image = load(name)
        width, height = Image.open(io.BytesIO(image)).size
        value = ocr.read_hud_clock(image, modules.clock.region_for(width, height))
        assert value is not None, f"{name}: время не прочитано"
        assert value["clock"] == expected, name


def test_player_colors_from_every_static_screenshot():
    from PIL import Image

    bar = BarColorService()
    for name, (_, expected) in PHOTOS.items():
        image = load(name)
        width, height = Image.open(io.BytesIO(image)).size
        colors = bar.read(image, modules.player_colors.region_for(width, height))
        assert [item["color"] for item in colors] == expected, name


def test_hud_clock_finds_its_region_without_hint():
    ocr = OcrService()
    for name, (expected, _) in PHOTOS.items():
        value = ocr.read_hud_clock(load(name))
        assert value is not None, f"{name}: время не найдено на снимке"
        assert value["clock"] == expected, name


def test_hud_clock_reports_unknown_on_blank_region():
    frame = blackout(photo("photo_2026-12-05_13-07-43.jpg"), modules.clock.region_for(1280, 720))
    buffer = io.BytesIO()
    frame.save(buffer, "PNG")
    assert OcrService().read_hud_clock(buffer.getvalue(), modules.clock.region_for(1280, 720)) is None


def test_player_colors_reports_nothing_on_blank_band():
    frame = blackout(photo("photo_2026-12-05_13-07-43.jpg"), modules.player_colors.region_for(1280, 720))
    buffer = io.BytesIO()
    frame.save(buffer, "PNG")
    assert BarColorService().read(buffer.getvalue(), modules.player_colors.region_for(1280, 720)) == []


def test_clock_asks_client_again_and_replaces_heap_value():
    async def scenario():
        first = photo("photo_2026-12-05_13-07-22.jpg")
        region = modules.clock.region_for(*first.size)
        # 1) время читается; 2) HUD закрыт — извлечь нельзя; 3) новый кадр с другим временем
        capture = ScriptedCapture(
            [first, blackout(first, region), photo("photo_2026-12-05_13-07-43.jpg")]
        )
        manager, link = session(capture, cases=("screenshot",))
        runtime = manager.get("s1").runtime
        try:
            assert await wait_for(
                lambda: (runtime.value("clock") is not None
                         and runtime.value("clock").value["clock"] == "00:07")
            ), "время с первого снимка не извлечено"
            first_version = runtime.value("clock").version
            # снимок с закрытым HUD приходит по TTL, дальше сервер просит клиента сам
            assert await wait_for(
                lambda: (runtime.value("clock") is not None
                         and runtime.value("clock").value["clock"] == "01:36")
            ), "сервер не заменил значение после повтора"
            value = runtime.value("clock")
            assert value.version > first_version
            assert value.value["seconds"] == 36
            assert runtime.value("screen").version == 3
            assert link.requests.count("screen") >= 3
            assert link.at[2] - link.at[1] < 0.95, "повтор пришёл не по запросу сервера, а по TTL"
        finally:
            manager.drop("s1")

    asyncio.run(scenario())


def test_colors_ask_client_again_and_replace_heap_value():
    async def scenario():
        first = photo("photo_2026-12-05_13-07-22.jpg")
        # авто-поиск смотрит всю верхнюю полосу: закрываем её целиком
        band = {
            "left": 0,
            "top": 0,
            "width": first.width,
            "height": int(first.height * 0.15),
        }
        capture = ScriptedCapture(
            [first, blackout(first, band), photo("photo_2026-12-05_13-07-43.jpg")]
        )
        manager, link = session(capture, cases=("screenshot",))
        runtime = manager.get("s1").runtime
        try:
            assert await wait_for(
                lambda: (runtime.value("player_colors") is not None
                         and len(runtime.value("player_colors").value["colors"]) == 1)
            ), "цвета с первого снимка не извлечены"
            first_version = runtime.value("player_colors").version
            assert await wait_for(
                lambda: (runtime.value("player_colors") is not None
                         and len(runtime.value("player_colors").value["colors"]) == 10)
            ), "цвета не обновились после повтора"
            value = runtime.value("player_colors")
            assert value.version > first_version
            assert [item["color"] for item in value.value["colors"]] == PLAYER_COLORS
            assert runtime.value("screen").version == 3
            assert link.requests.count("screen") >= 3
            assert link.at[2] - link.at[1] < 0.95
        finally:
            manager.drop("s1")

    asyncio.run(scenario())


def test_static_capture_cycles_photos_in_order():
    from client.capture.static import StaticCapture

    capture = StaticCapture(STATIC)
    assert len(capture.paths) == len(PHOTOS)
    frame = capture.grab()
    assert (frame.width, frame.height) == (1280, 720)
    assert capture.current() == capture.paths[1]
    for _ in range(len(capture.paths) - 1):
        capture.grab()
    assert capture.current() == capture.paths[0]


def test_no_value_without_hud_and_client_is_asked_again():
    async def scenario():
        frame = photo("photo_2026-12-05_13-07-43.jpg")
        top = {
            "left": 0,
            "top": 0,
            "width": frame.width,
            "height": int(frame.height * 0.10),
        }
        capture = ScriptedCapture([blackout(frame, top)])
        manager, link = session(capture, cases=("clock",))
        runtime = manager.get("s1").runtime
        try:
            assert await wait_for(lambda: link.requests.count("screen") >= 2, timeout=2.0), (
                "сервер не попросил новый снимок"
            )
            assert runtime.value("clock") is None, "неизвестное выдано за факт"
        finally:
            manager.drop("s1")

    asyncio.run(scenario())
