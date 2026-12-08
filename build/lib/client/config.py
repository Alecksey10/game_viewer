"""Адрес сервера в клиенте: флаг, окружение и файл `client.json`.

Порядок: `--server` / `--server-port`, затем `SERVER_URL`, затем файл настроек
(`client.json` в корне проекта, иначе `~/.config/dota-data/client.json`), иначе
`ws://127.0.0.1:8000/link`. В файле достаточно `{"server": "192.168.1.10"}`:
схема и порт дописываются, если их нет.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_PORT = 8000
DEFAULT_URL = f"ws://127.0.0.1:{DEFAULT_PORT}/link"
CONFIG_NAME = "client.json"
ROOT = Path(__file__).resolve().parent.parent


def config_paths() -> list[Path]:
    """Где искать настройки: сначала проект, потом домашний каталог пользователя."""
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    return [ROOT / CONFIG_NAME, base / "dota-data" / CONFIG_NAME]


def normalize(value: str, port: int | None = None) -> str:
    """Приводит ввод к адресу WebSocket: `1.2.3.4` → `ws://1.2.3.4:8000/link`."""
    text = (value or "").strip()
    if not text:
        raise ValueError("пустой адрес сервера")
    if "://" not in text:
        text = "ws://" + text
    parts = urlsplit(text)
    if not parts.hostname:
        raise ValueError(f"в адресе нет хоста: {value}")
    try:
        given_port = parts.port
    except ValueError as error:
        raise ValueError(f"плохой порт в адресе: {value}") from error
    scheme = {"http": "ws", "https": "wss"}.get(parts.scheme, parts.scheme or "ws")
    if scheme not in ("ws", "wss"):
        scheme = "ws"
    host = parts.hostname
    if ":" in host:  # IPv6 без скобок
        host = f"[{host}]"
    path = parts.path if parts.path not in ("", "/") else "/link"
    return f"{scheme}://{host}:{given_port or port or DEFAULT_PORT}{path}"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Флаги адреса сервера: общие для всех клиентских точек входа."""
    parser.add_argument(
        "--server",
        metavar="АДРЕС",
        help="сервер: ws://IP:8000/link, IP или host:port (по умолчанию из SERVER_URL или client.json)",
    )
    parser.add_argument(
        "--server-port", type=int, metavar="ПОРТ", help="порт сервера, если его нет в адресе"
    )


def from_argv(argv: list[str] | None = None) -> str:
    """Адрес сервера из флагов командной строки с остальными источниками.

    `--help` показывает флаги и порядок источников адреса.
    """
    parser = argparse.ArgumentParser(
        description="Клиент Dota data: адрес сервера флагом, SERVER_URL или client.json.",
        epilog=f"по умолчанию: {DEFAULT_URL}",
    )
    add_arguments(parser)
    args, _ = parser.parse_known_args(argv)
    return resolve(args.server, args.server_port)


def from_env() -> str | None:
    """Адрес из окружения: `SERVER_URL=10.0.0.5` или полный URL."""
    value = os.environ.get("SERVER_URL")
    return normalize(value) if value else None


def read_config() -> tuple[str | None, Path | None]:
    """Первый читаемый файл настроек: адрес и путь к нему."""
    for path in config_paths():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("server"):
            continue
        try:
            return normalize(str(data["server"]), _as_port(data.get("port"))), path
        except ValueError:
            continue
    return None, None


def resolve(cli: str | None = None, port: int | None = None) -> str:
    """Итоговый адрес: флаг сильнее окружения, окружение сильнее файла."""
    if cli:
        return normalize(cli, port)
    return from_env() or read_config()[0] or DEFAULT_URL


def save(url: str) -> Path:
    """Запоминает адрес в файле настроек, сохраняя остальные ключи."""
    target = next((path for path in config_paths() if path.exists()), config_paths()[-1])
    data: dict = {}
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        pass
    data["server"] = url
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _as_port(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None
