"""Адрес сервера в клиенте: флаг, окружение и файл `client.json`.

Порядок: `--server` / `--server-port`, затем `SERVER_URL`, затем файл настроек
(`client.json` в корне проекта, иначе `~/.config/dota-data/client.json`), иначе
`ws://127.0.0.1:8000/link`. В файле достаточно `{"server": "192.168.1.10"}`:
схема и порт дописываются, если их нет.

Документация: `requirements/implementation_plan.md` § 4 (адрес сервера),
`requirements/modules.md` § 12 (раздел `modules` и локальные настройки).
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
_ACTIVE: list[Path] | None = None


def use_config(path: str | Path) -> Path:
    """Фиксирует один файл настроек (флаг `--config` в CLI и тесты)."""
    global _ACTIVE
    _ACTIVE = [Path(path).expanduser()]
    return _ACTIVE[0]


def config_paths() -> list[Path]:
    """Где искать настройки: сначала проект, потом домашний каталог пользователя."""
    if _ACTIVE is not None:
        return list(_ACTIVE)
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


MODULES_DEFAULTS: dict = {
    "paths": [],
    "enabled": [],
    "disabled": [],
    "pins": {},
    "policy": "warn",
    "options": {},
}


def target_path() -> Path:
    """Файл настроек, который правим: существующий, иначе домашний `client.json`."""
    return next((path for path in config_paths() if path.exists()), config_paths()[-1])


def lock_path() -> Path:
    """Реестр установленного лежит рядом с настройками, которые правим."""
    return target_path().parent / "modules.lock.json"


def load() -> dict:
    """Весь файл настроек как словарь; битый или пустой — пустой словарь."""
    for path in config_paths():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            return loaded
    return {}


def update(**changes) -> Path:
    """Меняет ключи верхнего уровня, сохраняя остальные (адрес мы так и пишем)."""
    target = target_path()
    data = _read(target)
    data.update(changes)
    _write(target, data)
    return target


def modules_config() -> dict:
    """Раздел `modules`: пути, включённые/отключённые, заморозки, политика."""
    section = load().get("modules")
    section = dict(section) if isinstance(section, dict) else {}
    result = {key: _copy(value) for key, value in MODULES_DEFAULTS.items()}
    for key, value in section.items():
        if key in result and value is not None:
            result[key] = _copy(value)
    # `options` — карта «модуль → его локальные настройки»; мусор отбрасываем,
    # иначе одна опечатка в файле ломает разбор всех модулей.
    result["options"] = _options_section(result.get("options"))
    return result


def module_options(module_id: str) -> dict:
    """Локальные настройки одного модуля: `modules.options.<id>`.

    Это настройки клиента, а не контракт: сервер о них не знает, хеш модуля
    не меняется. Значения накладываются на умолчания самого модуля
    (`Handler.options`).
    """
    return dict(modules_config()["options"].get(str(module_id), {}))


def set_module_option(module_id: str, key: str, value) -> Path:
    """Записывает одну локальную настройку модуля, сохраняя остальные."""
    settings = modules_config()
    options = _options_section(settings["options"])
    options.setdefault(str(module_id), {})[str(key)] = value
    settings["options"] = options
    return save_modules(settings)


def remove_module_option(module_id: str, key: str) -> bool:
    """Убирает локальную настройку: модуль снова берёт своё умолчание."""
    settings = modules_config()
    options = _options_section(settings["options"])
    section = options.get(str(module_id))
    if not section or str(key) not in section:
        return False
    section.pop(str(key))
    if not section:
        options.pop(str(module_id))
    settings["options"] = options
    save_modules(settings)
    return True


def _options_section(value) -> dict[str, dict]:
    if not isinstance(value, dict):
        return {}
    return {
        str(module_id): dict(section)
        for module_id, section in value.items()
        if isinstance(section, dict)
    }


def _copy(value):
    return dict(value) if isinstance(value, dict) else list(value) if isinstance(value, list) else value


def save_modules(section: dict) -> Path:
    """Записывает раздел `modules` целиком, не трогая `server` и прочее."""
    merged = {**modules_config(), **dict(section)}
    target = target_path()
    data = _read(target)
    data["modules"] = merged
    _write(target, data)
    return target


def save(url: str) -> Path:
    """Запоминает адрес в файле настроек, сохраняя остальные ключи."""
    return update(server=url)


def _read(path: Path) -> dict:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_port(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None
