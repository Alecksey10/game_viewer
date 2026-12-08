"""Клиент одной командой: `python -m client`, `dota-client` — настоящий экран.

Демо без Dota — `dota-demo`; снимки из `static/` по кругу — `dota-static`;
логическая проба клиент↔сервер — `dota-probe`; разовый снимок и OCR часов —
`dota-capture`. Тестовые модули включаются `DOTA_EXTENSIONS=1` на обеих сторонах.

Точки входа и флаги: `requirements/implementation_plan.md` § 4; расширения:
`requirements/modules.md` § 10.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import suppress

import modules
from client import config
from client.logic.actions import ClientActions, ColorNotes
from client.logic.core import ClientCore
from client.logic.ws_link import WsClientLink

CASES = ("screenshot", "gank", "capture", "rune", "session")


def _server_url(argv: list[str] | None = None) -> str:
    """Адрес сервера: `--server` / `--server-port`, `SERVER_URL` или `client.json`."""
    return config.from_argv(argv)


async def _run(
    capture, session_id: str | None = None, gui: bool = True, cases: tuple[str, ...] | None = None
) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    extras = modules.extension_files() if modules.extensions_enabled() else ()
    cases = tuple(cases or CASES) + (tuple(modules.extension_cases()) if extras else ())
    session_id = session_id or os.environ.get("SESSION_ID") or f"client-{uuid.uuid4().hex[:8]}"
    link = WsClientLink(_server_url(), session_id)
    notes = ColorNotes(*modules.hero_color_notes.SOURCE)
    core = ClientCore(
        link,
        handlers=modules.client_handlers(capture, extras),
        tickers=modules.client_tickers(extras),
        sources=(notes.seed(),),
    )
    tasks = [asyncio.create_task(core.run(cases=cases), name="client-core")]
    if gui:
        import uvicorn

        from client.gui.web import create_gui_app

        host = os.environ.get("GUI_HOST", "127.0.0.1")
        port = int(os.environ.get("GUI_PORT", "8765"))
        app = create_gui_app(core.state, ClientActions(link, notes), link)
        server = uvicorn.Server(
            uvicorn.Config(app, host=host, port=port, log_level="warning")
        )
        print(
            f"сессия {session_id}, сервер {link.url}, GUI: http://{host}:{port}", flush=True
        )
        tasks.append(asyncio.create_task(server.serve(), name="client-gui"))
    else:
        print(f"сессия {session_id}, сервер {link.url}", flush=True)
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task


def start() -> None:
    """Настоящий клиент: `python -m client` и `dota-client` (экран через `mss`)."""
    from client.capture.mss_capture import MssCapture

    asyncio.run(_run(MssCapture()))


def start_demo() -> None:
    """Демо-клиент без Dota: `dota-demo` — нарисованный экран с часами и героями."""
    from client.capture.demo import DemoCapture

    asyncio.run(_run(DemoCapture()))


def start_static() -> None:
    """Снимки из `static/` по кругу: `dota-static` — время и цвета без игры и без экрана."""
    from client.capture.static import StaticCapture

    asyncio.run(_run(StaticCapture(), cases=("screenshot",)))


async def _probe(seconds: float = 20.0) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from client.capture.demo import DemoCapture

    session_id = os.environ.get("SESSION_ID") or f"probe-{uuid.uuid4().hex[:8]}"
    link = WsClientLink(_server_url(), session_id)
    notes = ColorNotes(*modules.hero_color_notes.SOURCE)
    core = ClientCore(
        link,
        handlers=modules.client_handlers(DemoCapture()),
        tickers=modules.client_tickers(),
        sources=(notes.seed(),),
    )
    task = asyncio.create_task(core.run(cases=CASES), name="probe-core")
    required = {"clock", "gank", "rune_timer"}
    try:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            gank = core.state.values.get("gank") or {}
            if required <= set(core.state.values) and gank.get("open"):
                break
            await asyncio.sleep(0.1)
        gank = core.state.values.get("gank") or {}
        ok = (
            required <= set(core.state.values)
            and bool(gank.get("open"))
            and bool(core.state.notifications)
        )
        print(json.dumps(core.state.snapshot(), ensure_ascii=False, indent=2), flush=True)
        if not ok:
            print("проба не прошла: нет времени, ганка или уведомлений")
        return 0 if ok else 1
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def probe() -> None:
    """Логическая проба клиент↔сервер: `dota-probe`, код возврата 0 при успехе."""
    raise SystemExit(asyncio.run(_probe()))


def capture_once() -> None:
    """Полный снимок экрана и OCR часов HUD: `dota-capture` (без GUI)."""
    from client.capture.mss_capture import MssCapture
    from services import OcrService

    capture = MssCapture()
    width, height = capture.size()
    frame = capture.grab()
    region = modules.clock.region_for(frame.width, frame.height)
    print(f"снимок {frame.width}x{frame.height}, байт {len(frame.png)}", flush=True)
    print(OcrService().read_hud_clock(frame.png, region))


if __name__ == "__main__":
    start()
