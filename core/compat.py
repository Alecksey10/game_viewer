"""Совместимость половин модуля: вердикты по манифестам обеих сторон.

Одна функция на сервер и на клиент, поэтому `dota modules verify`, GUI и рукопожатие
показывают одно и то же. Документация: `requirements/architecture/04_contracts.md` § 3.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from .shapes import matches

PROTOCOL = 2
EXPECTED_ON_CLIENT = ("requested", "client")
STATUSES = (
    "ok",
    "client_too_old",
    "client_too_new",
    "hash_mismatch",
    "missing_on_client",
    "missing_on_server",
    "unknown_to_server",
    "params_mismatch",
    "output_mismatch",
)
PROBLEM_STATUSES = tuple(status for status in STATUSES if status != "ok")


def verdicts(
    client: Iterable[Mapping],
    server: Iterable[Mapping],
    ranges: Mapping[str, Sequence] | None = None,
) -> list[dict]:
    """Сравнивает манифесты клиента и сервера по каждому модулю.

    `ranges` — `id` → требования зависимых модулей (`Need` либо `{"since", "until"}`):
    для `client`-модулей достаточно попадать в диапазоны, совпадение версий не нужно.
    """
    ranges = ranges or {}
    server_list = list(server)
    client_list = list(client)
    server_ids = {str(item["id"]) for item in server_list}
    client_by_id = {str(item["id"]): item for item in client_list}
    result: list[dict] = []
    seen: set[str] = set()
    for module in server_list:
        module_id = str(module["id"])
        if module.get("kind") not in EXPECTED_ON_CLIENT:
            continue
        seen.add(module_id)
        half = client_by_id.get(module_id)
        if half is None:
            result.append(
                {
                    "id": module_id,
                    "status": "missing_on_client",
                    "server": int(module.get("version", 1)),
                    "kind": module.get("kind"),
                }
            )
            continue
        result.append(_compare(module, half, ranges.get(module_id) or ()))
    for module in client_list:
        module_id = str(module["id"])
        if module_id not in seen and module_id not in server_ids:
            result.append(
                {
                    "id": module_id,
                    "status": "unknown_to_server",
                    "client": int(module.get("version", 1)),
                    "kind": module.get("kind"),
                }
            )
    return sorted(result, key=lambda item: item["id"])


def accepted(items: Iterable[Mapping]) -> set[str]:
    """`id`, которые можно использовать в сессии: только `ok`."""
    return {str(item["id"]) for item in items if item.get("status") == "ok"}


def summarize(items: Iterable[Mapping]) -> dict:
    """Счётчики для GUI и кодов возврата CLI."""
    verdicts_list = list(items)
    problems = [item for item in verdicts_list if item.get("status") != "ok"]
    return {
        "total": len(verdicts_list),
        "ok": len(verdicts_list) - len(problems),
        "problems": len(problems),
        "statuses": {item["status"]: item for item in problems},
    }


def exit_code(items: Iterable[Mapping], strict: bool = False) -> int:
    """0 — всё совпало, 1 — есть расхождения, 2 — `strict` и есть расхождения."""
    problems = summarize(items)["problems"]
    if not problems:
        return 0
    return 2 if strict else 1


def event_problem(contract, version, payload) -> str | None:
    """Проверка события клиента: версия модуля и форма значения.

    `None` — событие можно принимать; иначе текст причины для ответа и уведомления.
    """
    if version is not None:
        try:
            got = int(version)
        except (TypeError, ValueError):
            return f"{contract.id}: версия события не число ({version!r})"
        if got != contract.version:
            return f"{contract.id}: событие версии {got}, сервер ждёт {contract.version}"
    if contract.kind == "client" and contract.input is not None:
        if not matches(contract.input, payload):
            return f"{contract.id}: значение не соответствует объявленной форме"
    return None


def _compare(server: Mapping, client: Mapping, ranges: Sequence) -> dict:
    server_id = str(server["id"])
    server_version = int(server.get("version", 1))
    client_version = int(client.get("version", 1))
    server_hash = server.get("hash")
    client_hash = client.get("hash")
    base = {
        "id": server_id,
        "server": server_version,
        "client": client_version,
        "kind": server.get("kind"),
    }
    if client_version == server_version:
        if server_hash and client_hash and server_hash != client_hash:
            return {**base, "status": "hash_mismatch"}
        return {**base, "status": "ok"}
    if server.get("kind") == "client" and ranges:
        if all(_accepts(need, client_version) for need in ranges):
            return {**base, "status": "ok"}
    status = "client_too_old" if client_version < server_version else "client_too_new"
    return {**base, "status": status}


def _accepts(need, version: int) -> bool:
    if hasattr(need, "accepts"):
        return bool(need.accepts(version))
    since = int(need.get("since", 0)) if isinstance(need, Mapping) else 0
    until = need.get("until") if isinstance(need, Mapping) else None
    return version >= since and (until is None or version <= until)
