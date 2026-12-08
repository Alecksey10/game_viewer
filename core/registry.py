"""Реестр модулей: два прохода — регистрация и проверка требований и версий.

Документация: `requirements/architecture/04_contracts.md` § 2 и § 3.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from .contract import ID_PATTERN, KINDS, LATENCIES
from .module import Module


class RegistryError(ValueError):
    """Контракт нарушен: такой модуль регистрировать нельзя."""


class Registry:
    def __init__(self) -> None:
        self._modules: dict[str, Module] = {}
        self._dependents: dict[str, set[str]] = defaultdict(set)
        self._sealed = False

    def __contains__(self, module_id: str) -> bool:
        return module_id in self._modules

    def get(self, module_id: str) -> Module:
        try:
            return self._modules[module_id]
        except KeyError:
            raise RegistryError(f"модуль {module_id!r} не зарегистрирован") from None

    def register(self, module: Module) -> None:
        """Первый проход: поля одного модуля. Связи проверяются в `validate`."""
        contract = module.contract
        if not ID_PATTERN.fullmatch(contract.id):
            raise RegistryError(f"id {contract.id!r}: ожидался [a-z][a-z0-9_]*")
        if contract.id in self._modules:
            raise RegistryError(f"id {contract.id!r} уже занят")
        if not isinstance(contract.version, int) or isinstance(contract.version, bool):
            raise RegistryError(f"{contract.id}: версия должна быть целым числом")
        if contract.version <= 0:
            raise RegistryError(f"{contract.id}: версия должна быть больше нуля")
        if contract.kind not in KINDS:
            raise RegistryError(f"{contract.id}: неизвестный kind {contract.kind!r}")
        if contract.latency not in LATENCIES:
            raise RegistryError(f"{contract.id}: неизвестный latency {contract.latency!r}")
        if contract.ttl != "session":
            if not isinstance(contract.ttl, (int, float)) or isinstance(contract.ttl, bool):
                raise RegistryError(f"{contract.id}: ttl должен быть числом или 'session'")
            if contract.ttl <= 0:
                raise RegistryError(f"{contract.id}: ttl должен быть больше нуля")
        if contract.kind == "computed":
            if module.run is None:
                raise RegistryError(f"{contract.id}: computed без run")
            if not contract.needs:
                raise RegistryError(f"{contract.id}: computed должен иметь хотя бы один вход")
            if module.parse is not None:
                raise RegistryError(f"{contract.id}: у computed не может быть parse")
        elif contract.kind == "requested":
            if module.run is not None:
                raise RegistryError(f"{contract.id}: у requested не может быть run")
        elif module.run is not None or module.parse is not None:
            raise RegistryError(f"{contract.id}: у client нет run и parse")
        for need in contract.needs:
            if need.id == contract.id:
                raise RegistryError(f"{contract.id}: модуль не может зависеть от себя")
            if need.until is not None and need.until < need.since:
                raise RegistryError(f"{contract.id}: диапазон {need} пуст")
        self._modules[contract.id] = module
        self._sealed = False

    def validate(self) -> None:
        """Второй проход: провайдеры, диапазоны версий и цикл, после загрузки всех."""
        if self._sealed:
            return
        self._dependents.clear()
        for module in self._modules.values():
            contract = module.contract
            for need in contract.needs:
                provider = self._modules.get(need.id)
                if provider is None:
                    raise RegistryError(f"{contract.id}: вход {need.id!r} не зарегистрирован")
                if not need.accepts(provider.contract.version):
                    raise RegistryError(
                        f"{contract.id}: нужен {need}, а {need.id} версии "
                        f"{provider.contract.version}"
                    )
                self._dependents[need.id].add(contract.id)
        self._order(set(self._modules))
        self._sealed = True

    def dependents(self, module_id: str) -> frozenset[str]:
        self.validate()
        return frozenset(self._dependents.get(module_id, ()))

    def contracts(self) -> dict[str, "Contract"]:
        """Контракты всех модулей: для манифеста и сверки версий с клиентом."""
        return {module_id: module.contract for module_id, module in self._modules.items()}

    def manifests(self) -> list[dict]:
        return [contract.manifest() for contract in self.contracts().values()]

    def requirement_ranges(self) -> dict[str, list]:
        """Диапазоны версий, которые требуют зависимые модули: `id` → [Need]."""
        self.validate()
        ranges: dict[str, list] = defaultdict(list)
        for module in self._modules.values():
            for need in module.contract.needs:
                ranges[need.id].append(need)
        return dict(ranges)

    def closure(self, module_ids: Iterable[str]) -> set[str]:
        self.validate()
        return self._closure(module_ids)

    def order(self, module_ids: Iterable[str]) -> list[str]:
        self.validate()
        return self._order(self._closure(module_ids))

    def _closure(self, module_ids: Iterable[str]) -> set[str]:
        result: set[str] = set()
        stack = list(module_ids)
        while stack:
            module_id = stack.pop()
            if module_id in result:
                continue
            result.add(module_id)
            stack.extend(need.id for need in self.get(module_id).contract.needs)
        return result

    def _order(self, module_ids: set[str]) -> list[str]:
        pending = {
            module_id: {need.id for need in self._modules[module_id].contract.needs} & module_ids
            for module_id in module_ids
        }
        ordered: list[str] = []
        while pending:
            ready = sorted(module_id for module_id, needs in pending.items() if not needs)
            if not ready:
                raise RegistryError("цикл в графе зависимостей")
            for module_id in ready:
                ordered.append(module_id)
                del pending[module_id]
            for needs in pending.values():
                needs.difference_update(ready)
        return ordered
