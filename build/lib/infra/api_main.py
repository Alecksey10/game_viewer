"""Процесс api: `python -m infra.api_main`."""
from __future__ import annotations

import os

import uvicorn

from .api import create_app
from .redis_transport import RedisTransport


def main() -> None:
    transport = RedisTransport(os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    app = create_app(transport)
    uvicorn.run(
        app,
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8000")),
    )


if __name__ == "__main__":
    main()
