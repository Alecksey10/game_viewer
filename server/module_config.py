"""Чтение конфигов модулей и наложение оверрайдов из server.config.json или env.

Контракт:
- Модуль объявляет: CONFIG_FILE, CONFIG_SCHEMA, config_defaults
- server/module_config.py читает modules/<id>/data/CONFIG_FILE (JSON)
- Накладывает оверрайды из SERVER_MODULE_CONFIG_DIR/<id>.json
  или server.config.json (если задано ключом modules.<id>)
- Проверяет результат по CONFIG_SCHEMA
- Результат кладёт в services["module_configs"], который передаётся в RuntimeCtx.config()
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Iterable

log = logging.getLogger(__name__)

# Где искать конфиги модулей на сервере
MODULES_CONFIG_DIR = os.environ.get(
    "SERVER_MODULE_CONFIG_DIR", ""
)  # e.g. /path/to/modules/<id>/data overrides

SERVER_CONFIG_FILE = os.environ.get("SERVER_CONFIG_JSON", "")  # path to server config


def _read_json(path: str | None) -> dict | None:
    """Прочитать JSON-файл, вернуть dict или None при отсутствии/ошибке."""
    if path is None or not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log.warning("Не удалось прочитать конфиг %s: %s", p, e)
        return None


def _validate_schema(value: dict, schema: dict[str, Any]) -> dict | None:
    """Проверить, что value проходит schema (ключи имеют ожидаемые типы).
    Возвращает очищенный value или None при неудаче."""
    if not isinstance(value, dict):
        return None
    result: dict[str, Any] = {}
    for key, expected_type in schema.items():
        if key not in value:
            return None
        val = value[key]
        if expected_type is float and isinstance(val, (int, float)):
            result[key] = float(val)
        elif not isinstance(val, expected_type):
            return None
        else:
            result[key] = val
    return result


def load_module_configs(
    extra: Iterable[Any] = ()
) -> dict[str, dict[str, Any]]:
    """Загрузить конфиги всех зарегистрированных модулей.

    Возвращает dict: {module_id: {key: value, ...}} — то, что попадет в
    services["module_configs"] и далее в RuntimeCtx.config().

    Алгоритм:
    1. Для каждого модуля читает modules/<id>/data/CONFIG_FILE (JSON).
    2. Накладывает оверрайды из SERVER_MODULE_CONFIG_DIR/<id>.json
       (заменяет значения, не удаляет ключи).
    3. Накладывает оверрайды из server.config.json под ключом modules.<id>
       (при наличии env SERVER_CONFIG_JSON).
    4. Проверяет результат по CONFIG_SCHEMA модуля.
    5. Если валидация fails — возвращает config_defaults модуля.
    """
    result: dict[str, dict[str, Any]] = {}

    import modules

    all_modules = (*modules.MODULES, *extra)

    # Read server-level config if available
    server_config = _read_json(SERVER_CONFIG_FILE)

    for mod_file in all_modules:
        # Get the module object (could be a file with .module attribute)
        mod = getattr(mod_file, "module", None)
        if mod is None:
            continue

        mod_id = getattr(mod, "contract", None)
        if mod_id is None:
            continue
        mod_id = mod_id.id

        # Step 1: read module's own config file
        config_file = getattr(mod_file, "CONFIG_FILE", None) or getattr(mod, "CONFIG_FILE", None)
        base_config: dict[str, Any] = {}

        if config_file:
            mod_data_dir = Path(getattr(mod_file, "__file__", "")).parent
            cfg_path = mod_data_dir / config_file
            base_config = _read_json(str(cfg_path)) or {}

        # Step 2: apply overrides from SERVER_MODULE_CONFIG_DIR
        overrides: dict[str, Any] = {}
        override_dir = os.path.join(MODULES_CONFIG_DIR, mod_id) if MODULES_CONFIG_DIR else None
        if override_dir:
            ov_path = Path(override_dir) / "config.json"
            ov = _read_json(str(ov_path))
            if ov and isinstance(ov, dict):
                overrides = ov

        # Step 3: apply overrides from server.config.json
        if server_config and isinstance(server_config, dict):
            mod_over = server_config.get("modules", {}).get(mod_id, {})
            if isinstance(mod_over, dict):
                # Server overrides take precedence over module overrides
                overrides = {**overrides, **mod_over}

        # Step 4: validate against CONFIG_SCHEMA
        config_schema = getattr(mod_file, "CONFIG_SCHEMA", None) or getattr(mod, "CONFIG_SCHEMA", None)
        defaults = getattr(mod_file, "config_defaults", None) or getattr(mod, "config_defaults", {})

        validated = _validate_schema(base_config, config_schema) if config_schema else base_config
        if validated is None:
            # Invalid config — fall back to defaults
            validated = dict(defaults) if defaults else {}

        # Apply overrides on top of validated base
        # overrides keys that are in validated will replace; new keys from overrides are also added
        for key, val in overrides.items():
            if key in validated:
                validated[key] = val
            else:
                # Add new key if it's a known schema key, otherwise ignore
                if config_schema and key in config_schema:
                    validated[key] = val

        result[mod_id] = validated

    return result