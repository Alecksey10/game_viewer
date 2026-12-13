"""Гибкая система отображения карточек модулей без хардкода.

Карточка — это данные из модуля плюс схема, которую модуль сам объявляет
(`CARD_SCHEMA` в своём файле). GUI не знает имена модулей и их полей:
знакомый id берёт схему из реестра, неизвестный — общую карточку
из пар «ключ → значение».

Слои:
- `FieldFormatter` — общие примитивы форматирования (да/нет, округление, размер);
- `ModuleCardSchema` — схема одного модуля (заголовок, поля, свои форматтеры);
- `CardRegistry` — реестр схем, заполняемый автоматически из `modules`;
- `CardBuilder` — сборка карточек по данным и схемам.

Формат и уровни: `requirements/client_ui.md` § 3.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Callable


class FieldFormatter:
    """Общие примитивы GUI для форматирования значений."""

    @staticmethod
    def yes_no(value: Any) -> str:
        return "да" if value else "нет"

    @staticmethod
    def join_str(value: Any) -> str:
        if isinstance(value, (list, tuple)):
            return ", ".join(str(x) for x in value)
        return str(value)

    @staticmethod
    def round_float(value: Any) -> str:
        if isinstance(value, (int, float)):
            return str(round(float(value), 1))
        return str(value)

    @staticmethod
    def size_hw(value: Any) -> str:
        if isinstance(value, Mapping) and "width" in value and "height" in value:
            return f"{value['width']}×{value['height']}"
        return str(value)

    @classmethod
    def get(cls, name: str | Callable[[Any], Any] | None) -> Callable[[Any], Any]:
        if callable(name):
            return name
        if name and hasattr(cls, name):
            return getattr(cls, name)
        return str


# Тип схемы: dict из модуля (`CARD_SCHEMA`) — ровно то, что объявляет модуль.
Schema = dict[str, Any]


class ModuleCardSchema:
    """Схема карточки одного модуля: заголовок, поля, локальные форматтеры."""

    def __init__(
        self,
        module_id: str,
        title: str,
        fields: list[dict[str, Any]],
        formatters: Mapping[str, Callable[[Any], Any]] | None = None,
    ) -> None:
        self.module_id = module_id
        self.title = title
        self.fields = fields
        self.formatters = dict(formatters or {})

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ModuleCardSchema":
        return cls(
            module_id=data["module_id"],
            title=data["title"],
            fields=list(data.get("fields") or []),
            formatters=data.get("formatters"),
        )

    def render(self, data: Mapping[str, Any]) -> dict:
        rendered_fields = []
        for f_def in self.fields:
            key = f_def["key"]
            label = f_def.get("label", key)
            formatter_name = f_def.get("format")

            raw_val = data.get(key)
            if raw_val is None or raw_val == "":
                continue

            formatter = self.formatters.get(formatter_name) if formatter_name else None
            if formatter is None:
                formatter = FieldFormatter.get(formatter_name)
            value_str = formatter(raw_val)
            if value_str is None or value_str == "":
                continue
            rendered_fields.append({"label": str(label), "value": str(value_str)})

        return {"id": self.module_id, "title": self.title, "fields": rendered_fields}


class CardRegistry:
    """Реестр схем карточек модулей: динамическая регистрация и автодiscovery."""

    def __init__(self) -> None:
        self._schemas: dict[str, ModuleCardSchema] = {}
        self._discovered = False

    def register(self, schema: ModuleCardSchema | Mapping[str, Any]) -> None:
        if isinstance(schema, Mapping):
            schema = ModuleCardSchema.from_dict(schema)
        self._schemas[schema.module_id] = schema

    def get(self, module_id: str) -> ModuleCardSchema | None:
        self.discover()
        return self._schemas.get(module_id)

    def discover(self) -> None:
        """Заполнить реестр схемами из модулей (`CARD_SCHEMA`).

        Импорт ленивый: GUI не грузит модули до первого построения карточки,
        а расширения и ядро подключаются так же, как в рантайме.
        """
        if self._discovered:
            return
        self._discovered = True
        try:
            import modules as package
        except Exception:
            return

        files = list(getattr(package, "MODULES", ()))
        try:
            files.extend(package.extension_files())
        except Exception:
            pass
        try:
            from client import catalog

            found = catalog.scan(catalog.catalog_paths(), (), include_package=False)
            files.extend(entry.file for entry in found["entries"])
        except Exception:
            pass

        for file in files:
            try:
                schema = getattr(file, "CARD_SCHEMA", None)
            except Exception:
                continue
            if schema is not None:
                self.register(schema)


class CardBuilder:
    """Сборка карточек для GUI на основе данных и схем."""

    def __init__(self, registry: CardRegistry | None = None) -> None:
        self.registry = registry or CardRegistry()

    def build_card(self, module_id: str, value: Any) -> dict:
        data = value if isinstance(value, Mapping) else {"value": value}
        schema = self.registry.get(module_id)

        if schema is not None:
            return schema.render(data)

        return self._build_generic(module_id, data)

    def build_all(self, values: Mapping[str, Any]) -> list[dict]:
        return [self.build_card(m_id, val) for m_id, val in values.items()]

    @staticmethod
    def _build_generic(module_id: str, data: Mapping[str, Any]) -> dict:
        fields = []
        for key, item in data.items():
            if item is None:
                continue
            if isinstance(item, bool):
                val_str = FieldFormatter.yes_no(item)
            elif isinstance(item, (str, int, float)):
                val_str = str(item)
            else:
                val_str = json.dumps(item, ensure_ascii=False, default=str)[:120]
            fields.append({"label": str(key), "value": val_str})
        return {"id": module_id, "title": module_id, "fields": fields}


# Глобальные инстансы для обратной совместимости
_default_registry = CardRegistry()
_default_builder = CardBuilder(_default_registry)


def card(module_id: str, value: Any) -> dict:
    return _default_builder.build_card(module_id, value)


def build_cards(values: Mapping[str, Any]) -> list[dict]:
    return _default_builder.build_all(values)