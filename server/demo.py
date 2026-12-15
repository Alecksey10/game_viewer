"""Демо без Redis: api и engine в одном процессе. `python -m server.demo`.

Документация: `requirements/architecture/04_contracts.md` § 8.
"""
from __future__ import annotations

import asyncio
import logging
import os

import uvicorn

import modules
from infra.api import create_app
from infra.engine import make_on_expire, make_on_value, run
from infra.link import TransportClientLink
from infra.memory import MemoryTransport

from .build import build_registry, build_services
from .cases import build_cases
from .notices import build_rules
from .sessions import SessionManager


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    extras = modules.extension_files() if modules.extensions_enabled() else ()
    transport = MemoryTransport()
    registry = build_registry(extras)
    
    # Load module configs
    from server.module_config import load_module_configs
    module_configs = load_module_configs(extras)
    
    manager = SessionManager(
        registry,
        build_cases(modules.extension_cases() if extras else None),
        link_factory=lambda session_id: TransportClientLink(transport, session_id),
        on_value=make_on_value(transport, build_rules(extras)),
        on_expire=make_on_expire(transport),
        services=build_services(extras),
        runtime_options={"module_configs": module_configs},
    )
    app = create_app(transport, registry=registry)
    host = os.environ.get("SERVER_HOST", "127.0.0.1")
    port = int(os.environ.get("SERVER_PORT", "8000"))
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="info"))
    tasks = [
        asyncio.create_task(server.serve(), name="demo-api"),
        asyncio.create_task(run(transport, manager), name="demo-engine"),
    ]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()


def start() -> None:
    """Точка входа: `python -m server` и `dota-server`."""
    asyncio.run(main())


if __name__ == "__main__":
    start()
