"""Каталог модулей клиента: пакет, расширения и внешние пути.

Один вход для CLI, GUI и `client/__main__`: что нашли, что выбрано, что собрать
и с чем рукопожатие не сойдётся. Контракт модуля — `core/contract.py`, правила
совместимости — `core/compat.py`, описание — `requirements/architecture/03_extension.md`.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from core import Registry, RegistryError, compat

import modules as package


@dataclass(frozen=True)
class Entry:
    """Один модуль каталога: контракт, поставщик (пакет или путь) и файл модуля."""

    id: str
    kind: str
    version: int
    contract: Any
    path: str
    provider: str
    file: Any = field(default=None, compare=False, repr=False)

    @property
    def hash(self) -> str:
        return self.contract.hash()

    @property
    def has_ticker(self) -> bool:
        return hasattr(self.file, "ticker")

    @property
    def has_handler(self) -> bool:
        return hasattr(self.file, "Handler")

    @property
    def has_source(self) -> bool:
        """Однократное значение клиента (`SOURCE`): `hero_color_notes` и подобные."""
        return hasattr(self.file, "SOURCE")

    @property
    def has_half(self) -> bool:
        return self.has_ticker or self.has_handler or self.has_source

    @property
    def options(self) -> dict:
        """Локальные настройки модуля: умолчания файла плюс `client.json`.

        Клиентские настройки не входят в контракт и хеш: сервер их не видит.
        """
        from client import config

        defaults: dict = {}
        handler = getattr(self.file, "Handler", None)
        declared = getattr(handler, "options", None)
        if isinstance(declared, Mapping):
            defaults.update(declared)
        ticker = getattr(self.file, "ticker", None)
        declared = getattr(ticker, "settings", None)
        if isinstance(declared, Mapping):
            defaults.update(declared)
        return {**defaults, **config.module_options(self.id)}

    def row(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "version": self.version,
            "hash": self.hash,
            "path": self.path,
            "provider": self.provider,
            "halves": [
                name
                for name, present in (
                    ("ticker", self.has_ticker),
                    ("handler", self.has_handler),
                    ("source", self.has_source),
                )
                if present
            ],
            "options": self.options,
        }


def catalog_paths() -> list[Path]:
    """Пути внешних модулей из настроек, развёрнутые `~` и переменные."""
    from client import config

    result = []
    for value in config.modules_config()["paths"]:
        path = Path(str(value)).expanduser()
        result.append(path if path.is_absolute() else (Path.cwd() / path))
    return result


def scan(
    paths: Iterable[str | Path] = (),
    extensions: Iterable[str] | None = None,
    include_package: bool = True,
) -> dict:
    """Собирает каталог: пакет, расширения (если включены) и внешние пути.

    `extensions` — список id расширений; `None` — все, если включён `DOTA_EXTENSIONS=1`.
    `include_package=False` — только внешние пути (проверка добавления и каталогов).
    """
    entries: list[Entry] = []
    problems: list[dict] = []
    if include_package:
        entries, problems = _package_entries(extensions)
    for path in paths:
        loaded, failed = _load_path(Path(path))
        entries.extend(loaded)
        problems.extend(failed)
    return {"entries": entries, "problems": problems}


def scan_paths(paths: Iterable[str | Path]) -> dict:
    """Только внешние пути: без пакета — для `add`, `scaffold` и панели GUI."""
    return scan(paths, None, include_package=False)


def _package_entries(extensions: Iterable[str] | None) -> tuple[list[Entry], list[dict]]:
    entries: list[Entry] = []
    problems: list[dict] = []
    for file in package.MODULES:
        entry = _entry(file, "package", _module_path(file, "modules"))
        if entry is not None:
            entries.append(entry)
        else:
            problems.append({"code": "bad_module", "provider": "package"})
    for file in _extension_files(extensions):
        entry = _entry(file, "extension", _module_path(file, "modules/extensions"))
        if entry is not None:
            entries.append(entry)
        else:
            problems.append({"code": "bad_module", "provider": "extension"})
    return entries, problems


def resolve(
    entries: Iterable[Entry],
    enabled: Iterable[str] = (),
    disabled: Iterable[str] = (),
    pins: Mapping[str, int] | None = None,
) -> tuple[dict[str, Entry], list[dict]]:
    """Итоговый набор: конфликты путей, заморозки версий, включённые модули."""
    pins = {str(key): int(value) for key, value in dict(pins or {}).items()}
    chosen: dict[str, Entry] = {}
    problems: list[dict] = []
    for entry in entries:
        existing = chosen.get(entry.id)
        if existing is None:
            chosen[entry.id] = entry
        elif existing.hash == entry.hash:
            continue
        elif pins.get(entry.id) == entry.version:
            chosen[entry.id] = entry
        else:
            problems.append(
                {
                    "code": "duplicate_module",
                    "id": entry.id,
                    "paths": [existing.path, entry.path],
                    "hint": "одинаковый id из разных поставщиков; укажите pin или уберите путь",
                }
            )
    for module_id, version in pins.items():
        candidates = [entry for entry in entries if entry.id == module_id and entry.version == version]
        if not candidates:
            problems.append({"code": "pin_missing", "id": module_id, "version": version})
        else:
            chosen[module_id] = candidates[0]
    enabled_list = [str(item) for item in enabled]
    disabled_set = {str(item) for item in disabled}
    selected: dict[str, Entry] = {}
    for module_id, entry in chosen.items():
        if module_id in disabled_set:
            continue
        if enabled_list and module_id not in enabled_list:
            continue
        selected[module_id] = entry
    for module_id in enabled_list:
        if module_id not in chosen:
            problems.append({"code": "not_found", "id": module_id})
    return selected, problems


def build(selected: Mapping[str, Entry], capture) -> dict:
    """Половины выбранных модулей и карта контрактов для рукопожатия.

    Локальные настройки (`modules.options.<id>`) применяются здесь, при сборке:
    это оптимизация клиента, и сервер о ней не знает.
    """
    from dataclasses import replace

    handlers = []
    tickers = []
    sources = []
    contracts: dict[str, Any] = {}
    for entry in selected.values():
        contracts[entry.id] = entry.contract
        settings = entry.options
        if entry.has_handler:
            handler = entry.file.Handler(capture)
            handler.contract = entry.contract
            handler.settings = settings
            handlers.append(handler)
        if entry.has_ticker:
            tickers.append(
                replace(entry.file.ticker, contract=entry.contract, settings=settings)
            )
        if entry.has_source:
            sources.append(tuple(entry.file.SOURCE))
    return {
        "handlers": handlers,
        "tickers": tickers,
        "sources": sources,
        "contracts": contracts,
    }


def manifest(selected: Mapping[str, Entry]) -> list[dict]:
    """Манифест выбранных половин: то, что клиент объявляет в рукопожатии."""
    result = []
    for entry in sorted(selected.values(), key=lambda item: item.id):
        if not entry.has_half:
            continue
        result.append(
            {
                "id": entry.id,
                "kind": entry.kind,
                "version": entry.version,
                "hash": entry.hash,
            }
        )
    return result


def contracts(selected: Mapping[str, Entry]) -> dict[str, Any]:
    return {entry.id: entry.contract for entry in selected.values()}


def verify_local(selected: Mapping[str, Entry]) -> list[str]:
    """Самопроверка без сервера: контракты, версии и цикл графа."""
    registry = Registry()
    try:
        for entry in selected.values():
            registry.register(entry.file.module)
        registry.validate()
    except (RegistryError, AttributeError) as error:
        return [str(error)]
    return []


def verify_remote(
    client_manifest: list[dict], url: str, timeout: float = 5.0
) -> dict:
    """Рукопожатие с живым сервером (синхронно): вердикты по модулям."""
    return asyncio.run(verify_remote_async(client_manifest, url, timeout))


async def verify_remote_async(
    client_manifest: list[dict], url: str, timeout: float = 5.0
) -> dict:
    """То же из уже работающего цикла событий (маршрут GUI)."""
    import websockets

    message = {
        "type": "register",
        "session_id": "verify-cli",
        "protocol": compat.PROTOCOL,
        "modules": client_manifest,
        "events": [],
        "handlers": [],
        "cases": [],
    }
    async with websockets.connect(url, open_timeout=timeout) as ws:
        await ws.send(json.dumps(message))
        reply = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
    return {
        "protocol": reply.get("protocol", 1),
        "server": reply.get("server") or [],
        "verdicts": reply.get("verdicts") or [],
    }


def lock(selected: Mapping[str, Entry]) -> dict:
    return {
        "modules": {
            entry.id: {
                "version": entry.version,
                "kind": entry.kind,
                "hash": entry.hash,
                "path": entry.path,
                "provider": entry.provider,
            }
            for entry in sorted(selected.values(), key=lambda item: item.id)
        }
    }


def drift(selected: Mapping[str, Entry], saved: Mapping[str, Any]) -> list[dict]:
    """Что изменилось с прошлой проверки: версии, хеши и набор модулей."""
    saved_modules = dict(saved.get("modules") or {}) if isinstance(saved, Mapping) else {}
    result = []
    for module_id, entry in sorted(selected.items()):
        previous = saved_modules.get(module_id)
        if previous is None:
            result.append({"id": module_id, "status": "new"})
        elif previous.get("hash") != entry.hash:
            result.append(
                {"id": module_id, "status": "changed", "was": previous.get("version"), "now": entry.version}
            )
    for module_id in sorted(set(saved_modules) - set(selected)):
        result.append({"id": module_id, "status": "gone"})
    return result


def _extension_files(extensions: Iterable[str] | None):
    files = package.extension_files()
    if extensions is None:
        return files if package.extensions_enabled() else ()
    wanted = {str(item) for item in extensions}
    result = []
    for file in files:
        module = getattr(file, "module", None)
        contract = getattr(module, "contract", None)
        if contract is not None and contract.id in wanted:
            result.append(file)
    return result


def _entry(file: Any, provider: str, path: str) -> Entry | None:
    module = getattr(file, "module", None)
    contract = getattr(module, "contract", None)
    if contract is None:
        return None
    return Entry(
        id=contract.id,
        kind=contract.kind,
        version=contract.version,
        contract=contract,
        path=path,
        provider=provider,
        file=file,
    )


def _module_path(file: Any, base: str) -> str:
    """Путь модуля для каталога: пакет — с косой чертой, файл — с `.py`."""
    name = getattr(file, "__name__", "").rsplit(".", 1)[-1]
    return f"{base}/{name}/" if hasattr(file, "__path__") else f"{base}/{name}.py"


def _load_path(path: Path) -> tuple[list[Entry], list[dict]]:
    """Импорт модулей из файла, каталога или пакета.

    Файл — один модуль. Каталог — его `*.py` и подкаталоги-пакеты `<id>/` с
    `__init__.py`; путь к самому пакету тоже принимается. Пакет грузится
    целиком, поэтому работают относительные импорты и `data/` рядом с ним.
    """
    entries: list[Entry] = []
    problems: list[dict] = []
    candidates: list[tuple[Path, Path | None]] = []
    if path.is_file():
        candidates = [(path, None)]
    elif path.is_dir():
        if (path / "__init__.py").is_file():
            candidates = [(path / "__init__.py", path)]
        else:
            for child in sorted(path.iterdir()):
                if child.is_dir() and (child / "__init__.py").is_file():
                    candidates.append((child / "__init__.py", child))
                elif (
                    child.is_file()
                    and child.suffix == ".py"
                    and not child.name.startswith("_")
                ):
                    candidates.append((child, None))
    if not candidates:
        return entries, [{"code": "path_missing", "path": str(path)}]
    for file_path, package_dir in candidates:
        try:
            file = _import(file_path, package_dir)
        except Exception as error:  # импорт = исполнение кода, ошибку показываем целиком
            problems.append({"code": "import_failed", "path": str(file_path), "error": str(error)})
            continue
        entry = _entry(file, str(path), str(file_path))
        if entry is None:
            problems.append({"code": "no_contract", "path": str(file_path)})
            continue
        entries.append(entry)
    return entries, problems


def _import(file_path: Path, package_dir: Path | None = None) -> Any:
    """Импорт файла или пакета: у пакета каталог становится путём поиска."""
    stem = package_dir.name if package_dir is not None else file_path.stem
    name = f"dota_module_{stem}_{abs(hash(str(file_path.resolve()))) & 0xFFFF:x}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name,
        file_path,
        submodule_search_locations=[str(package_dir)] if package_dir is not None else None,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"не удалось прочитать {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module
