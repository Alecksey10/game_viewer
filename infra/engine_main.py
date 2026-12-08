"""Процесс engine: `python -m infra.engine_main`.

Документация: `requirements/implementation_plan.md` § 4.
"""
from __future__ import annotations

import asyncio
import logging
import os

import modules
from server.build import build_registry, build_services
from server.cases import build_cases
from server.notices import build_rules
from server.sessions import SessionManager

from .engine import make_on_expire, make_on_value, run
from .link import TransportClientLink
from .redis_transport import RedisTransport


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    extras = modules.extension_files() if modules.extensions_enabled() else ()
    transport = RedisTransport(os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    manager = SessionManager(
        build_registry(extras),
        build_cases(modules.extension_cases() if extras else None),
        link_factory=lambda session_id: TransportClientLink(transport, session_id),
        on_value=make_on_value(transport, build_rules(extras)),
        on_expire=make_on_expire(transport),
        services=build_services(extras),
    )
    await run(transport, manager)


def start() -> None:
    """Точка входа: `python -m infra.engine_main` и `dota-engine`."""
    asyncio.run(main())


if __name__ == "__main__":
    start()
