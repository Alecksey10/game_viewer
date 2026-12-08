"""Тесты манифеста контракта и правил совместимости клиента и сервера.

Код: `core/contract.py`, `core/compat.py`, `core/shapes.py`; документация:
`requirements/architecture/04_contracts.md` § 3.
"""
from __future__ import annotations

import modules
from core import Contract, Need, compat, define, shapes


def contract(**changes):
    base = dict(
        id="clock",
        kind="computed",
        version=2,
        needs=(),
        output=shapes.object_(clock=shapes.string()),
        ttl=1.0,
    )
    base.update(changes)
    return Contract(**base)


def half(module_id: str, version: int, kind: str = "requested", hash_: str | None = None):
    return {"id": module_id, "version": version, "kind": kind, "hash": hash_}


def test_manifest_is_stable_and_has_hash():
    first = contract().manifest()
    second = contract().manifest()
    assert first == second
    assert first["id"] == "clock" and first["version"] == 2
    assert first["output"] == {"clock": "string"}
    assert first["hash"].startswith("sha256:")


def test_manifest_hash_changes_with_interface_not_with_version():
    base = contract().hash()
    assert contract().hash() == base
    assert contract(version=3).hash() != base
    assert contract(output=shapes.object_(clock=shapes.integer())).hash() != base


def test_shapes_describe_and_matches():
    assert shapes.describe(shapes.object_(a=shapes.integer())) == {"a": "integer"}
    assert shapes.describe(shapes.map_(shapes.string())) == "map<string>"
    assert shapes.describe(None) is None
    shape = shapes.object_(now=shapes.number())
    assert shapes.matches(shape, {"now": 1.5})
    assert not shapes.matches(shape, {"now": "поздно"})
    assert not shapes.matches(shape, {})


def test_verdicts_cover_every_status():
    server = [
        {"id": "screen", "kind": "requested", "version": 1, "hash": "h1"},
        {"id": "minimap", "kind": "requested", "version": 1, "hash": "h1"},
        {"id": "clock", "kind": "computed", "version": 2, "hash": "h1"},
        {"id": "hero_colors", "kind": "computed", "version": 1, "hash": "h1"},
    ]
    client = [
        {"id": "screen", "kind": "requested", "version": 1, "hash": "h1"},
        {"id": "minimap", "kind": "requested", "version": 2, "hash": "h1"},
        {"id": "time", "kind": "client", "version": 1, "hash": "h1"},
    ]
    found = {item["id"]: item for item in compat.verdicts(client, server)}
    assert found["screen"]["status"] == "ok"
    assert found["minimap"]["status"] == "client_too_new"
    assert "clock" not in found
    assert found["time"]["status"] == "unknown_to_server"


def test_missing_on_client_and_hash_mismatch():
    server = [{"id": "screen", "kind": "requested", "version": 1, "hash": "h1"}]
    assert compat.verdicts([], server)[0]["status"] == "missing_on_client"
    mismatch = compat.verdicts([half("screen", 1, hash_="h2")], server)
    assert mismatch[0]["status"] == "hash_mismatch"


def test_client_kind_accepts_version_inside_need_range():
    server = [{"id": "time", "kind": "client", "version": 1, "hash": "h1"}]
    ranges = {"time": [Need("time", 1, 2)]}
    same = compat.verdicts([half("time", 1, "client")], server, ranges)
    newer = compat.verdicts([half("time", 2, "client")], server, ranges)
    too_new = compat.verdicts([half("time", 3, "client")], server, ranges)
    assert [item["status"] for item in same] == ["ok"]
    assert [item["status"] for item in newer] == ["ok"]
    assert [item["status"] for item in too_new] == ["client_too_new"]


def test_exit_codes_and_summary():
    ok = [{"id": "screen", "status": "ok"}]
    bad = [{"id": "screen", "status": "client_too_old"}]
    assert compat.exit_code(ok) == 0
    assert compat.exit_code(bad) == 1
    assert compat.exit_code(bad, strict=True) == 2
    assert compat.summarize(bad)["problems"] == 1


def test_event_problem_checks_version_and_shape():
    notes = modules.hero_color_notes.module.contract
    good = {"rev": 1, "overrides": {}, "refresh": []}
    assert compat.event_problem(notes, 1, good) is None
    assert compat.event_problem(notes, None, good) is None
    assert "версии" in compat.event_problem(notes, 2, good)
    assert "форме" in compat.event_problem(notes, 1, {"rev": 1})
    screen = modules.screen.module.contract
    assert compat.event_problem(screen, 1, {"data": "x", "width": 1, "height": 2}) is None


def test_registry_manifests_and_requirement_ranges():
    from server.build import build_registry

    registry = build_registry()
    registry.validate()
    manifests = {item["id"]: item for item in registry.manifests()}
    assert manifests["clock"]["version"] == modules.clock.module.contract.version
    assert manifests["clock"]["output"]["clock"] == "string"
    ranges = registry.requirement_ranges()
    assert any(need.accepts(1) and not need.accepts(2) for need in ranges["hero_color_notes"])


def test_defined_contract_without_run_registers():
    module = define(contract(id="probe_manifest", kind="computed", needs=("time 1..1",)))
    assert module.contract.manifest()["needs"] == ["time 1..1"]
