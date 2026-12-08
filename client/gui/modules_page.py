"""Данные панели «Модули» для GUI: тот же каталог и настройки, что у CLI.

GUI ничего не решает сам: строки таблицы, вердикты и пути приходят отсюда,
действия (`enable/disable/path/verify`) — те же функции `client.catalog`.
Описание маршрутов: `requirements/client_ui.md` § 3.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from client import catalog, config
from core import compat


def modules_view(server_manifest: Iterable[Mapping] = (), verdicts: Iterable[Mapping] = ()) -> dict:
    """Таблица модулей: каталог, выбор, состояние сверки и настройки путей."""
    settings = config.modules_config()
    found = catalog.scan(catalog.catalog_paths(), settings.get("extensions") or None)
    selected, problems = catalog.resolve(
        found["entries"],
        settings.get("enabled") or (),
        settings.get("disabled") or (),
        settings.get("pins") or {},
    )
    statuses = {str(item["id"]): item for item in verdicts}
    rows = []
    for entry in sorted(found["entries"], key=lambda item: item.id):
        verdict = statuses.get(entry.id) or {}
        rows.append(
            {
                **entry.row(),
                "selected": entry.id in selected,
                "installed": entry.has_half,
                "status": verdict.get("status", "не проверено"),
                "server": verdict.get("server"),
            }
        )
    return {
        "modules": rows,
        "problems": found["problems"] + problems,
        "paths": list(settings["paths"]),
        "enabled": list(settings["enabled"]),
        "disabled": list(settings["disabled"]),
        "policy": settings["policy"],
        "config": str(config.target_path()),
        "lock": str(config.lock_path()),
        "server": list(server_manifest),
        "summary": compat.summarize(verdicts),
    }


def add_path(value: str) -> dict:
    """Добавляет путь к модулям после импорта; битый путь не сохраняется."""
    path = Path(str(value)).expanduser()
    if not str(value).strip():
        return {"ok": False, "error": "пустой путь"}
    if not path.exists():
        return {"ok": False, "error": f"путь не найден: {path}"}
    found = catalog.scan_paths([path])
    if found["problems"]:
        return {"ok": False, "error": "; ".join(
            f"{item.get('code')}: {item.get('path') or item.get('error')}" for item in found["problems"]
        )}
    settings = config.modules_config()
    paths = list(settings["paths"])
    if str(path) not in paths:
        paths.append(str(path))
    config.save_modules({**settings, "paths": paths})
    return {"ok": True, "added": str(path), "modules": [entry.id for entry in found["entries"]]}


def remove_path(value: str) -> dict:
    settings = config.modules_config()
    paths = [item for item in settings["paths"] if item != str(value)]
    if len(paths) == len(settings["paths"]):
        return {"ok": False, "error": f"путь не найден в настройках: {value}"}
    config.save_modules({**settings, "paths": paths})
    return {"ok": True, "removed": str(value)}


def toggle(module_id: str, enabled: bool) -> dict:
    """Включает или отключает модуль в настройках (применяется при перезапуске)."""
    settings = config.modules_config()
    enabled_list = list(settings["enabled"])
    disabled = set(settings["disabled"])
    if enabled:
        disabled.discard(module_id)
        if enabled_list and module_id not in enabled_list:
            enabled_list.append(module_id)
    else:
        disabled.add(module_id)
        enabled_list = [item for item in enabled_list if item != module_id]
    config.save_modules(
        {**settings, "enabled": enabled_list, "disabled": sorted(disabled)}
    )
    return {"ok": True, "id": module_id, "enabled": enabled}


def set_option(module_id: str, key: str, value: Any) -> dict:
    """Локальная настройка модуля: та же запись, что у `dota-modules option`."""
    if not str(module_id).strip() or not str(key).strip():
        return {"ok": False, "error": "нужны модуль и ключ настройки"}
    entry = _entry(module_id)
    if entry is None:
        return {"ok": False, "error": f"модуль {module_id!r} не найден"}
    path = config.set_module_option(entry.id, key, value)
    return {
        "ok": True,
        "id": entry.id,
        "key": key,
        "value": value,
        "options": {**entry.options, key: value},
        "config": str(path),
    }


def remove_option(module_id: str, key: str) -> dict:
    """Убрать локальную настройку: модуль снова берёт своё умолчание."""
    entry = _entry(module_id)
    if entry is None:
        return {"ok": False, "error": f"модуль {module_id!r} не найден"}
    if not config.remove_module_option(entry.id, key):
        return {"ok": False, "error": f"{entry.id}.{key}: локальной настройки нет"}
    return {"ok": True, "id": entry.id, "key": key, "options": entry.options}


def _entry(module_id: str):
    settings = config.modules_config()
    found = catalog.scan(catalog.catalog_paths(), settings.get("extensions") or None)
    return next((item for item in found["entries"] if item.id == module_id), None)


async def verify(server: str | None = None) -> dict:
    """Рукопожатие с сервером и вердикты: то же, что `dota-modules verify`."""
    settings = config.modules_config()
    found = catalog.scan(catalog.catalog_paths(), settings.get("extensions") or None)
    selected, problems = catalog.resolve(
        found["entries"],
        settings.get("enabled") or (),
        settings.get("disabled") or (),
        settings.get("pins") or {},
    )
    manifest = catalog.manifest(selected)
    url = config.normalize(server) if server else config.resolve()
    try:
        remote = await catalog.verify_remote_async(manifest, url)
    except Exception as error:
        return {"ok": False, "error": f"сервер {url}: {error}", "verdicts": [], "modules": manifest}
    return {
        "ok": True,
        "server": remote["server"],
        "verdicts": remote["verdicts"],
        "modules": manifest,
        "local": catalog.verify_local(selected),
        "problems": found["problems"] + problems,
        "code": compat.exit_code(remote["verdicts"]),
    }


def apply_hint() -> dict:
    """Перезапуск клиента: набор половин собирается при старте процесса."""
    return {
        "ok": True,
        "restart": True,
        "hint": "набор модулей применяется при перезапуске клиента",
    }
