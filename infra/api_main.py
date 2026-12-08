"""Процесс api: `python -m infra.api_main`.

Документация: `requirements/implementation_plan.md` § 4.
"""
from __future__ import annotations

import os

import uvicorn

import modules
from server.build import build_registry

from .api import create_app
from .redis_transport import RedisTransport


def main() -> None:
    transport = RedisTransport(os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    extras = modules.extension_files() if modules.extensions_enabled() else ()
    # реестр нужен только для сверки манифестов клиента при подключении
    app = create_app(transport, registry=build_registry(extras))
    uvicorn.run(
        app,
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8000")),
    )


if __name__ == "__main__":
    main()
