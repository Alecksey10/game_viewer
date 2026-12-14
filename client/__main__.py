"""Клиент одной командой: `python -m client`, `dota-client` — настоящий экран.

Демо без Dota — `dota-demo`; снимки из `static/` по кругу — `dota-static`;
логическая проба клиент↔сервер — `dota-probe`; разовый снимок и OCR часов —
`dota-capture`. Тестовые модули включаются `DOTA_EXTENSIONS=1` на обеих сторонах.

Точки входа и флаги: `requirements/implementation_plan.md` § 4; расширения:
`requirements/modules.md` § 10.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
import uuid
from contextlib import suppress

import modules
from client import catalog, config
from client.logic.actions import ClientActions, ColorNotes
from client.logic.core import ClientCore
from client.logic.ws_link import WsClientLink

CASES = ("screenshot", "gank", "capture", "rune", "session")


def _server_url(argv: list[str] | None = None) -> str:
    """Адрес сервера: `--server` / `--server-port`, `SERVER_URL` или `client.json`."""
    return config.from_argv(argv)


def _arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Флаги клиента: адрес сервера и пути к установленным модулям."""
    parser = argparse.ArgumentParser(
        prog="dota-client",
        description="Клиент Dota data: адрес сервера и набор модулей.",
    )
    config.add_arguments(parser)
    parser.add_argument(
        "--modules-path",
        action="append",
        default=[],
        metavar="ПУТЬ",
        help="каталог или файл с модулями клиента (можно несколько раз)",
    )
    args, _ = parser.parse_known_args(argv)
    return args


def _assembled(capture, module_paths: tuple[str, ...] = ()) -> dict:
    """Выбранные модули из каталога: пути из флагов, `client.json` и пакета."""
    settings = config.modules_config()
    paths = list(module_paths) if module_paths else catalog.catalog_paths()
    found = catalog.scan(paths, settings.get("extensions") or None)
    selected, problems = catalog.resolve(
        found["entries"],
        settings.get("enabled") or (),
        settings.get("disabled") or (),
        settings.get("pins") or {},
    )
    local = catalog.verify_local(selected)
    if local:
        logging.warning("модули: проверка не прошла: %s", "; ".join(local))
        if settings.get("policy") == "strict":
            raise RuntimeError("модули не прошли проверку: " + "; ".join(local))
    for problem in found["problems"] + problems:
        logging.warning("модули: %s %s", problem.get("code"), problem.get("id") or problem.get("path"))
    locked = catalog.lock(selected)
    try:
        saved = json.loads(config.lock_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    drift = catalog.drift(selected, saved)
    if drift and saved:
        logging.warning("модули изменились с прошлой проверки: %s", ", ".join(
            f"{item['id']} ({item['status']})" for item in drift
        ))
    try:
        config.lock_path().parent.mkdir(parents=True, exist_ok=True)
        config.lock_path().write_text(
            json.dumps(locked, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as error:
        logging.warning("реестр модулей не записан: %s", error)
    return {**catalog.build(selected, capture), "selected": selected, "problems": problems}


async def _run(
    capture,
    session_id: str | None = None,
    gui: bool = True,
    cases: tuple[str, ...] | None = None,
    module_paths: tuple[str, ...] = (),
) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    halves = _assembled(capture, module_paths)
    selected_ids = set(halves["contracts"])
    extension_cases = {
        case_id: needed
        for case_id, needed in modules.extension_cases().items()
        if needed <= selected_ids
    }
    cases = tuple(cases or CASES) + tuple(extension_cases)
    session_id = session_id or os.environ.get("SESSION_ID") or f"client-{uuid.uuid4().hex[:8]}"
    link = WsClientLink(_server_url(), session_id)
    notes = ColorNotes(*modules.hero_color_notes.SOURCE)
    core = ClientCore(
        link,
        handlers=halves["handlers"],
        tickers=halves["tickers"],
        sources=halves["sources"],
        contracts=halves["contracts"],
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


def _start(run) -> None:
    """Запуск клиента: в `strict` расхождение модулей — ошибка и код 2."""
    try:
        asyncio.run(run())
    except RuntimeError as error:
        print(f"ошибка: {error}", file=sys.stderr)
        raise SystemExit(2) from error


def start() -> None:
    """Настоящий клиент: `python -m client` и `dota-client` (экран через `mss`)."""
    from client.capture.mss_capture import MssCapture

    args = _arguments()
    _start(lambda: _run(MssCapture(), module_paths=tuple(args.modules_path)))


def start_demo() -> None:
    """Демо-клиент без Dota: `dota-demo` — нарисованный экран с часами и героями."""
    from client.capture.demo import DemoCapture

    args = _arguments()
    _start(lambda: _run(DemoCapture(), module_paths=tuple(args.modules_path)))


def start_static() -> None:
    """Снимки из `static/` по кругу: `dota-static` — вся цепочка без игры и без экрана."""
    from client.capture.static import StaticCapture

    args = _arguments()
    _start(lambda: _run(StaticCapture(), module_paths=tuple(args.modules_path)))


async def _probe(seconds: float = 20.0, module_paths: tuple[str, ...] = ()) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from client.capture.demo import DemoCapture

    session_id = os.environ.get("SESSION_ID") or f"probe-{uuid.uuid4().hex[:8]}"
    link = WsClientLink(_server_url(), session_id)
    halves = _assembled(DemoCapture(), module_paths)
    core = ClientCore(
        link,
        handlers=halves["handlers"],
        tickers=halves["tickers"],
        sources=halves["sources"],
        contracts=halves["contracts"],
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
    args = _arguments()
    raise SystemExit(asyncio.run(_probe(module_paths=tuple(args.modules_path))))


def capture_once() -> None:
    """Полный снимок экрана и OCR часов HUD: `dota-capture` (без GUI)."""
    from client.capture.mss_capture import MssCapture
    from modules.clock.service import OcrService

    capture = MssCapture()
    width, height = capture.size()
    frame = capture.grab()
    region = modules.clock.region_for(frame.width, frame.height)
    print(f"снимок {frame.width}x{frame.height}, байт {len(frame.png)}", flush=True)
    print(OcrService().read_hud_clock(frame.png, region))


if __name__ == "__main__":
    start()
