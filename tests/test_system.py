"""Тесты клиента и сервера: конверт `Frame`, регистрация половин, OCR и сервисы."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import re
from contextlib import suppress

import modules
from client.capture.base import Frame
from modules.clock.service import OcrService, parse_clock
from modules.hero_colors.service import ColorRecognitionService
from modules.hero_players.service import PlayerRecognitionService
from modules.hero_positions.service import PositionRecognitionService
from modules.heroes.service import HeroRecognitionService
from modules.player_colors.service import BarColorService
from client.capture.demo import DemoCapture
from client.capture.fake import FakeCapture
from client.logic.actions import ClientActions, ColorNotes
from client.logic.core import ClientCore, encode_payload
from client.logic.state import ClientState
from client.logic.tickers import Ticker
from core import Event, EventKind, Inbox, ValueView
from server.build import build_registry, build_services
from server.cases import CASES
from server.sessions import SessionManager

CLOCK_BYTES = b"\x89PNG clock 01:34"
HERO_BYTES = (
    b"\x89PNG heroes:Rubick,Lina;0.9;colors:Rubick=blue,Lina=red;clock 01:55"
)
EMPTY_NOTES = {"rev": 0, "overrides": {}, "refresh": []}


class FakeOcr:
    """Подставной OCR: читает время из метки в байтах, без библиотеки."""

    def read_clock(self, image):
        match = re.search(rb"(\d{1,2}:\d{2})", image)
        return parse_clock(match.group(1).decode()) if match else None

    def read_hud_clock(self, image, region=None):
        return self.read_clock(image)


class FixedOcr:
    def __init__(self, value):
        self.value = value

    def read_clock(self, image):
        return self.value

    def read_hud_clock(self, image, region=None):
        return self.value


def fake_services() -> dict:
    return {
        "ocr": FakeOcr(),
        "bar_colors": BarColorService(),
        "hero_recognition": HeroRecognitionService(),
        "color_recognition": ColorRecognitionService(),
        "player_recognition": PlayerRecognitionService(),
        "position_recognition": PositionRecognitionService(),
    }


async def drain() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


class FakeClientLink:
    def __init__(self) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()
        self.sent_events: list[tuple[str, dict]] = []
        self.versions: list[tuple[str, int]] = []
        self.responses: list[tuple] = []
        self.commands: list[tuple[str, dict]] = []
        self.registration = None

    async def connect(self, capabilities, cases):
        self.registration = (capabilities, tuple(cases))

    async def send_event(self, module_id, payload, version=None):
        self.sent_events.append((module_id, payload))
        if version is not None:
            self.versions.append((module_id, version))

    async def send_response(self, request_id, ok, payload=None, error=None):
        self.responses.append((request_id, ok, payload, error))

    async def send_command(self, kind, **params):
        self.commands.append((kind, params))

    async def receive(self):
        while True:
            yield await self.queue.get()


def test_client_registers_from_module_files():
    async def scenario():
        link = FakeClientLink()
        core = ClientCore(
            link,
            handlers=modules.client_handlers(FakeCapture()),
            tickers=modules.client_tickers(),
        )
        task = asyncio.create_task(core.run())
        await drain()
        assert link.registration is not None
        capabilities, cases = link.registration
        assert capabilities["handlers"] == ["minimap", "screen"]
        assert capabilities["events"] == ["time"]
        assert "gank" in cases
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_client_returns_abstract_frame_as_envelope():
    async def scenario():
        link = FakeClientLink()
        capture = FakeCapture()
        core = ClientCore(link, handlers=modules.client_handlers(capture))
        task = asyncio.create_task(core.run())
        await drain()
        await link.queue.put(
            {"type": "request", "request_id": "r1", "id": "screen", "params": {}}
        )
        await asyncio.sleep(0.05)
        assert link.responses
        request_id, ok, payload, _ = link.responses[0]
        assert request_id == "r1" and ok is True
        assert payload == encode_payload(Frame(4, 4, b"png-stub"))
        assert payload["format"] == "png"
        assert base64.b64decode(payload["data"]) == b"png-stub"
        assert capture.last_region is None
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_client_rejects_unknown_handler():
    async def scenario():
        link = FakeClientLink()
        core = ClientCore(link, handlers=[])
        task = asyncio.create_task(core.run())
        await drain()
        await link.queue.put(
            {"type": "request", "request_id": "r1", "id": "unknown", "params": {}}
        )
        await drain()
        assert link.responses
        assert link.responses[0][1] is False
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_client_updates_state_from_notify_and_value():
    async def scenario():
        link = FakeClientLink()
        core = ClientCore(link, handlers=[])
        task = asyncio.create_task(core.run())
        await drain()
        await link.queue.put({"type": "notify", "text": "возможен ганк"})
        await link.queue.put({"type": "value", "id": "gank_window", "payload": {"open": True}})
        await drain()
        assert "возможен ганк" in core.state.notifications
        assert core.state.values["gank_window"] == {"open": True}
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_client_drops_value_on_expire():
    async def scenario():
        link = FakeClientLink()
        core = ClientCore(link, handlers=[])
        task = asyncio.create_task(core.run())
        await drain()
        await link.queue.put(
            {
                "type": "value",
                "id": "clock",
                "payload": {"clock": "01:34", "minutes": 1, "seconds": 34},
            }
        )
        await drain()
        assert core.state.values["clock"]["seconds"] == 34
        await link.queue.put({"type": "expire", "id": "clock"})
        await drain()
        assert "clock" not in core.state.values
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_client_ticker_sends_events():
    async def scenario():
        link = FakeClientLink()
        core = ClientCore(link, handlers=[], tickers=[Ticker("time", 0.01)])
        task = asyncio.create_task(core.run())
        await asyncio.sleep(0.05)
        assert any(module_id == "time" for module_id, _ in link.sent_events)
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def envelope(image: bytes = b"png-stub") -> dict:
    return {
        "format": "png",
        "data": base64.b64encode(image).decode("ascii"),
        "width": 4,
        "height": 4,
    }


class FakeLink:
    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or envelope()
        self.calls = 0

    async def request(self, module_id, params=None):
        self.calls += 1
        return self.payload


def test_screen_case_requests_and_parses_screenshot():
    async def scenario():
        link = FakeLink()
        manager = SessionManager(
            build_registry(), CASES, link_factory=lambda session_id: link, services=fake_services()
        )
        manager.register("s1", handlers={"screen"}, cases=("screen",))
        await asyncio.sleep(0.05)
        assert link.calls >= 1
        value = manager.get("s1").runtime.value("screen")
        assert value is not None
        assert value.value["image"] == b"png-stub"
        manager.drop("s1")

    asyncio.run(scenario())


def test_event_without_declaration_is_dropped():
    async def scenario():
        manager = SessionManager(build_registry(), CASES, services=fake_services())
        manager.register("s1", events=set(), cases=("gank",))
        assert manager.on_event("s1", 1, "time", {"now": 1.0}) is False
        manager.drop("s1")

    asyncio.run(scenario())


def test_event_for_inactive_module_is_dropped():
    async def scenario():
        manager = SessionManager(build_registry(), CASES, services=fake_services())
        manager.register("s1", events={"time"}, cases=())
        assert manager.on_event("s1", 1, "time", {"now": 1.0}) is False
        manager.drop("s1")

    asyncio.run(scenario())


def test_duplicate_seq_is_dropped():
    async def scenario():
        manager = SessionManager(build_registry(), CASES, services=fake_services())
        manager.register("s1", events={"time"}, cases=("gank",))
        assert manager.on_event("s1", 5, "time", {"now": 60.0}) is True
        assert manager.on_event("s1", 5, "time", {"now": 61.0}) is False
        manager.drop("s1")

    asyncio.run(scenario())


def test_two_cases_share_module_by_refcount():
    async def scenario():
        manager = SessionManager(
            build_registry(),
            CASES,
            link_factory=lambda session_id: FakeLink(),
            services=fake_services(),
        )
        manager.register("s1", handlers={"screen"}, cases=("clock", "screenshot"))
        manager.deactivate_case("s1", "screenshot")
        assert manager.get("s1").runtime.is_active("clock") is True
        manager.deactivate_case("s1", "clock")
        assert manager.get("s1").runtime.is_active("clock") is False
        manager.drop("s1")

    asyncio.run(scenario())


class ScriptedCapture:
    """Кадр целиком: часы и цвета читает сервер, клиент регион не выбирает."""

    def __init__(self, full: bytes, width: int = 1280, height: int = 720) -> None:
        self._full = full
        self.width = width
        self.height = height
        self.last_region = None

    def size(self):
        return self.width, self.height

    def grab(self, region=None):
        self.last_region = region
        return Frame(self.width, self.height, self._full)


class LoopbackLink:
    """Клиент и сервер в одном процессе: хендлер модуля отдаёт `Frame`."""

    def __init__(self, handlers) -> None:
        self._handlers = {handler.id: handler for handler in handlers}
        self.calls: list[str] = []

    async def request(self, module_id, params=None):
        self.calls.append(module_id)
        return encode_payload(self._handlers[module_id].run(params))


def test_client_sends_seed_notes_once():
    async def scenario():
        link = FakeClientLink()
        notes = ColorNotes(*modules.hero_color_notes.SOURCE)
        core = ClientCore(link, handlers=[], sources=(notes.seed(),))
        task = asyncio.create_task(core.run())
        await drain()
        capabilities, _ = link.registration
        assert capabilities["events"] == ["hero_color_notes"]
        assert link.sent_events == [("hero_color_notes", EMPTY_NOTES)]
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_color_notes_accumulate_overrides_and_refresh_requests():
    notes = ColorNotes(*modules.hero_color_notes.SOURCE)
    override = notes.override("Lina", "blue")
    assert override == {"rev": 1, "overrides": {"Lina": "blue"}, "refresh": []}
    refresh = notes.refresh("Lina")
    assert refresh == {"rev": 2, "overrides": {}, "refresh": ["Lina"]}
    assert notes.refresh() == {"rev": 3, "overrides": {}, "refresh": ["*"]}

    class Link:
        def __init__(self) -> None:
            self.events: list[tuple[str, dict]] = []
            self.commands: list[tuple[str, dict]] = []

        async def send_event(self, module_id, payload):
            self.events.append((module_id, payload))

        async def send_command(self, kind, **params):
            self.commands.append((kind, params))

    async def scenario():
        link = Link()
        actions = ClientActions(link, ColorNotes(*modules.hero_color_notes.SOURCE))
        await actions.override_color("Lina", "green")
        await actions.refresh_colors("Lina")
        await actions.refresh_colors()
        assert [module_id for module_id, _ in link.events] == ["hero_color_notes"] * 3
        assert [payload["rev"] for _, payload in link.events] == [1, 2, 3]
        assert link.events[0][1]["overrides"] == {"Lina": "green"}
        assert link.events[1][1]["refresh"] == ["Lina"]
        assert link.events[2][1]["refresh"] == ["*"]

    asyncio.run(scenario())


def test_clock_from_periodic_screen_end_to_end():
    async def scenario():
        capture = ScriptedCapture(CLOCK_BYTES)
        manager = SessionManager(
            build_registry(),
            CASES,
            link_factory=lambda session_id: LoopbackLink(modules.client_handlers(capture)),
            services=fake_services(),
        )
        manager.register("s1", handlers={"screen"}, cases=("clock",))
        await asyncio.sleep(0.1)
        value = manager.get("s1").runtime.value("clock")
        assert value is not None
        assert value.value["minutes"] == 1
        assert value.value["seconds"] == 34
        assert value.value["clock"] == "01:34"
        assert capture.last_region is None
        manager.drop("s1")

    asyncio.run(scenario())


def test_heroes_colors_and_gank_end_to_end():
    async def scenario():
        capture = ScriptedCapture(HERO_BYTES)
        manager = SessionManager(
            build_registry(),
            CASES,
            link_factory=lambda session_id: LoopbackLink(modules.client_handlers(capture)),
            services=fake_services(),
        )
        manager.register(
            "s1",
            events={"time", "hero_color_notes"},
            handlers={"screen", "minimap"},
            cases=("gank_window", "colors"),
        )
        await drain()
        assert manager.on_event("s1", 1, "hero_color_notes", EMPTY_NOTES) is True
        assert manager.on_event("s1", 2, "time", {"now": 125.0}) is True
        await asyncio.sleep(0.1)
        runtime = manager.get("s1").runtime
        heroes = runtime.value("heroes")
        assert heroes is not None
        assert heroes.value["heroes"] == ["Rubick", "Lina"]
        colors = runtime.value("hero_colors")
        assert colors is not None
        assert colors.value["colors"] == {"Rubick": "blue", "Lina": "red"}
        gank = runtime.value("gank_window")
        assert gank is not None
        assert gank.value["open"] is True
        assert gank.value["minute"] == 2
        manager.drop("s1")

    asyncio.run(scenario())


def render_screen(text: str, width: int = 1280, height: int = 720) -> bytes:
    """Полный кадр с часами HUD там, где их ищет сервер: белые цифры на тёмном фоне."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (width, height), "black")
    region = modules.clock.region_for(width, height)
    left, top = region["left"], region["top"]
    font = ImageFont.load_default(size=max(8, region["height"] - 2))
    draw = ImageDraw.Draw(image)
    box = draw.textbbox((0, 0), text, font=font)
    x = left + (region["width"] - (box[2] - box[0])) // 2 - box[0]
    y = top + (region["height"] - (box[3] - box[1])) // 2 - box[1]
    draw.text((x, y), text, font=font, fill="white")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def test_parse_clock_bounds():
    assert parse_clock("00:00")["clock"] == "00:00"
    assert parse_clock("23:59")["seconds"] == 59
    assert parse_clock("24:00")["minutes"] == 24
    assert parse_clock("999:59")["minutes"] == 999
    assert parse_clock("23:60") is None
    assert parse_clock("1000:00") is None
    assert parse_clock("9:05")["clock"] == "09:05"
    assert parse_clock("0905")["clock"] == "09:05"


class GameTimeCtx:
    """Ctx для `game_time`: часы и тикер меняет сам тест между событиями."""

    def __init__(self, minutes: int, seconds: int, tick: float, wall: float) -> None:
        self.hud = (minutes, seconds)
        self.version = 1
        self.tick = tick
        self.wall = wall
        self.published: list[dict] = []

    def get(self, module_id: str):
        if module_id == "clock":
            minutes, seconds = self.hud
            return ValueView(
                {"clock": "", "minutes": minutes, "seconds": seconds}, 0.0, self.version
            )
        if module_id == "time":
            return ValueView({"now": self.tick}, 0.0, 1)
        return None

    def now(self) -> float:
        return self.wall

    def publish(self, value) -> None:
        self.published.append(value)


def test_game_time_follows_clock_and_stops_on_pause():
    async def scenario():
        ctx = GameTimeCtx(1, 36, tick=5.0, wall=0.0)
        inbox = Inbox()
        task = asyncio.create_task(modules.game_time.module.run(inbox, ctx))
        await drain()
        inbox.push(Event(EventKind.UPDATE, "time"))
        await asyncio.sleep(0.01)
        assert ctx.published[-1] == {"now": 96.0, "clock": "01:36", "paused": False}

        # Часы на снимке не меняются, а тикер идёт: это пауза, время стоит.
        ctx.tick, ctx.wall = 9.0, 5.0
        inbox.push(Event(EventKind.UPDATE, "time"))
        await asyncio.sleep(0.01)
        assert ctx.published[-1]["paused"] is True
        assert ctx.published[-1]["now"] == 96.0

        # Новое чтение часов сбрасывает паузу и поправляет время.
        ctx.hud, ctx.version = (2, 0), 2
        ctx.tick, ctx.wall = 10.0, 6.0
        inbox.push(Event(EventKind.UPDATE, "clock"))
        await asyncio.sleep(0.01)
        assert ctx.published[-1] == {"now": 120.0, "clock": "02:00", "paused": False}

        inbox.close()
        await task

    asyncio.run(scenario())


def test_clock_reads_real_png_with_real_ocr():
    async def scenario():
        png = render_screen("23:59")
        capture = ScriptedCapture(png)
        manager = SessionManager(
            build_registry(),
            CASES,
            link_factory=lambda session_id: LoopbackLink(modules.client_handlers(capture)),
            services=build_services(),
        )
        manager.register("s1", handlers={"screen"}, cases=("clock",))
        await asyncio.sleep(1.0)
        value = manager.get("s1").runtime.value("clock")
        assert value is not None, "настоящий OCR не вернул время"
        assert value.value["clock"] == "23:59"
        manager.drop("s1")

    asyncio.run(scenario())


def test_clock_same_module_two_services():
    """Изоляция: один и тот же модуль, разные сервисы — разный вывод."""

    async def run_with(value: dict) -> dict:
        manager = SessionManager(
            build_registry(),
            CASES,
            link_factory=lambda session_id: LoopbackLink(
                modules.client_handlers(ScriptedCapture(CLOCK_BYTES))
            ),
            services={"ocr": FixedOcr(value)},
        )
        manager.register("s1", handlers={"screen"}, cases=("clock",))
        await asyncio.sleep(0.05)
        result = manager.get("s1").runtime.value("clock").value
        manager.drop("s1")
        return result

    async def scenario():
        first = await run_with({"clock": "01:34", "minutes": 1, "seconds": 34})
        second = await run_with({"clock": "23:59", "minutes": 23, "seconds": 59})
        assert first["seconds"] == 34
        assert second["seconds"] == 59
        assert second["clock"] == "23:59"

    asyncio.run(scenario())


def test_client_state_snapshot_is_json_ready():
    state = ClientState()
    state.set_value("screen", {"image": b"\x89PNG", "width": 1920, "height": 1080})
    state.add_notification("возможен ганк")
    snapshot = state.snapshot()
    assert snapshot["values"]["screen"]["image"] == "<4 байт>"
    assert snapshot["values"]["screen"]["width"] == 1920
    notice = snapshot["notifications"][0]
    assert notice["text"] == "возможен ганк"
    assert (notice["level"], notice["source"]) == ("info", "client")
    assert notice["at"] > 0
    assert state.notifications == ["возможен ганк"]
    assert state.image == b"\x89PNG"
    json.dumps(snapshot)


def test_demo_capture_is_valid_png_with_markers():
    from PIL import Image

    capture = DemoCapture(clock="23:59", heroes=("Lina", "Axe"))
    frame = capture.grab()
    assert (frame.width, frame.height) == (1920, 1080)
    assert Image.open(io.BytesIO(frame.png)).size == (1920, 1080)
    heroes, confidence = HeroRecognitionService().recognize(frame.png)
    assert heroes == ["Lina", "Axe"]
    assert confidence == 0.9
    assert ColorRecognitionService().recognize(frame.png) == {
        "Lina": "red",
        "Axe": "green",
    }


def test_demo_capture_clock_reads_with_real_ocr():
    frame = DemoCapture(clock="23:59").grab()
    region = modules.clock.region_for(frame.width, frame.height)
    value = OcrService().read_hud_clock(frame.png, region)
    assert value is not None, "настоящий OCR не прочитал нарисованные часы"
    assert value["clock"] == "23:59"


def test_demo_capture_players_marker():
    capture = DemoCapture(heroes=("Lina", "Axe"), missing=(), missing_after=None)
    players = PlayerRecognitionService().recognize(capture.grab().png)
    assert players == {"Lina": "Player 1", "Axe": "Player 2"}


def test_demo_capture_minimap_has_positions():
    region = modules.minimap.region_for(1920, 1080)
    capture = DemoCapture(heroes=("Lina", "Axe"), missing=(), missing_after=None)
    crop = capture.grab(region)
    assert (crop.width, crop.height) == (region["width"], region["height"])
    detected = PositionRecognitionService().recognize(crop.png)
    assert set(detected) == {"red", "green"}
    for x, y in detected.values():
        assert 0 <= x < region["width"] and 0 <= y < region["height"]


POSITIONS_BOTH = b"\x89PNG positions:blue=40,60|red=120,140;"
POSITIONS_BLUE = b"\x89PNG positions:blue=44,64;"


class MinimapCapture:
    """Скрипт: миникарта сначала с двумя героями, потом без Lina."""

    def __init__(self) -> None:
        self.width = 1920
        self.height = 1080
        self.calls = 0

    def size(self):
        return self.width, self.height

    def grab(self, region=None):
        if region is None:
            return Frame(4, 4, HERO_BYTES)
        self.calls += 1
        return Frame(216, 216, POSITIONS_BOTH if self.calls == 1 else POSITIONS_BLUE)


def test_off_lane_gank_and_rune_end_to_end(monkeypatch):
    async def scenario():
        monkeypatch.setattr(modules.hero_off_lane, "OFF_LANE_SECONDS", 0.4)
        capture = MinimapCapture()
        manager = SessionManager(
            build_registry(),
            CASES,
            link_factory=lambda session_id: LoopbackLink(modules.client_handlers(capture)),
            services=fake_services(),
        )
        manager.register(
            "s1",
            events={"time", "hero_color_notes"},
            handlers={"screen", "minimap"},
            cases=("gank", "rune"),
        )
        await asyncio.sleep(0.2)
        assert manager.on_event("s1", 1, "hero_color_notes", EMPTY_NOTES) is True
        assert manager.on_event("s1", 2, "time", {"now": 115.0}) is True
        await asyncio.sleep(0.1)
        rune = manager.get("s1").runtime.value("rune_timer")
        assert rune is not None
        assert rune.value["open"] is True
        assert rune.value["seconds_left"] == 5.0
        assert rune.value["next_minute"] == 2
        await asyncio.sleep(2.0)
        runtime = manager.get("s1").runtime
        positions = runtime.value("hero_positions")
        assert positions is not None
        assert {item["hero"] for item in positions.value["positions"]} == {"Rubick"}
        off_lane = runtime.value("hero_off_lane")
        assert off_lane is not None
        assert off_lane.value["heroes"] == ["Lina"]
        gank = runtime.value("gank")
        assert gank is not None
        assert gank.value["open"] is True
        assert gank.value["heroes"] == ["Lina"]
        manager.drop("s1")

    asyncio.run(scenario())
