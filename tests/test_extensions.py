"""Тесты встраиваемости модулей и тестовой цепочки `probe_*`.

Устройство расширений: `requirements/architecture/03_extension.md`,
цепочка: `requirements/modules.md` § 10.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import modules
from client.capture.fake import FakeCapture
from core import Contract, EventKind, RegistryError, define, shapes
from server.build import build_registry
from server.cases import CASES, build_cases
from server.sessions import SessionManager


async def drain() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


def test_core_registry_has_no_probe_modules():
    registry = build_registry()
    assert "probe_tick" not in registry
    assert "probe_summary" not in registry


def test_extensions_register_without_touching_core():
    extras = modules.extension_files()
    registry = build_registry(extras)
    assert registry.order(["probe_summary"]) == [
        "probe_tick",
        "time",
        "probe_echo",
        "probe_chain",
        "probe_health",
        "probe_summary",
    ]
    # ядровый `time` не знает, что его читает расширение
    assert "probe_health" in registry.dependents("time")
    assert registry.get("time").contract.needs == ()


def test_extension_cases_merge_with_core_cases():
    cases = build_cases(modules.extension_cases())
    assert cases["probe"] == frozenset(
        {"probe_tick", "probe_echo", "probe_chain", "probe_health", "probe_summary"}
    )
    assert cases["screenshot"] == CASES["screenshot"]


def test_extension_halves_are_collected_from_files():
    extras = modules.extension_files()
    tickers = modules.client_tickers(extras)
    probe = next(ticker for ticker in tickers if ticker.id == "probe_tick")
    payload = probe.payload(3.0)
    assert payload["tick"] >= 1 and payload["at"] == 3.0
    assert [handler.id for handler in modules.client_handlers(FakeCapture(), extras)] == [
        "screen",
        "minimap",
    ]


def test_probe_chain_end_to_end():
    async def scenario():
        manager = SessionManager(
            build_registry(modules.extension_files()),
            build_cases(modules.extension_cases()),
        )
        manager.register("s1", events={"time", "probe_tick"}, cases=("probe",))
        await asyncio.sleep(0.02)
        assert manager.on_event("s1", 1, "time", {"now": 12.5}) is True
        assert manager.on_event("s1", 2, "probe_tick", {"tick": 1, "at": 1.0}) is True
        await asyncio.sleep(0.2)
        runtime = manager.get("s1").runtime
        try:
            assert runtime.value("probe_echo").value == {"tick": 1, "echo": "tick-1"}
            assert runtime.value("probe_chain").value["ticks"] == 1
            health = runtime.value("probe_health").value
            assert health["ok"] is True and health["seconds"] == 12.5
            summary = runtime.value("probe_summary").value
            assert summary["ok"] is True
            assert summary["text"] == "проверка: 1 тиков, 12.5 с сессии"
        finally:
            manager.drop("s1")

    asyncio.run(scenario())


def test_new_module_extends_chain_without_editing_old_ones():
    """Наращивание: новый модуль требует старый, старые о нём не знают."""

    async def run_extra(inbox, ctx):
        async for event in inbox:
            if event.kind is EventKind.EXPIRE:
                continue
            source = ctx.get("probe_summary")
            if source is None:
                continue
            ctx.publish({"message": source.value["text"].upper()})

    async def scenario():
        extra = SimpleNamespace(
            module=define(
                Contract(
                    id="probe_total",
                    kind="computed",
                    version=1,
                    needs=("probe_summary 1..1",),
                    output=shapes.object_(message=shapes.string()),
                    ttl=15.0,
                    latency="fast",
                ),
                run_extra,
            )
        )
        extras = modules.extension_files() + (extra,)
        cases = build_cases({**modules.extension_cases(), "probe_total": {"probe_total"}})
        manager = SessionManager(build_registry(extras), cases)
        manager.register("s1", events={"time", "probe_tick"}, cases=("probe_total",))
        await asyncio.sleep(0.02)
        manager.on_event("s1", 1, "time", {"now": 12.5})
        manager.on_event("s1", 2, "probe_tick", {"tick": 1, "at": 1.0})
        await asyncio.sleep(0.2)
        runtime = manager.get("s1").runtime
        try:
            assert runtime.value("probe_summary") is not None
            assert runtime.value("probe_total").value == {
                "message": "ПРОВЕРКА: 1 ТИКОВ, 12.5 С СЕССИИ"
            }
        finally:
            manager.drop("s1")

    asyncio.run(scenario())


def test_broken_extension_is_rejected_with_module_id():
    async def run_bad(inbox, ctx):
        async for _ in inbox:
            return

    bad = SimpleNamespace(
        module=define(
            Contract(
                id="probe_broken",
                kind="computed",
                version=1,
                needs=("probe_missing 1..1",),
                output=shapes.number(),
                ttl=5.0,
                latency="fast",
            ),
            run_bad,
        )
    )
    registry = build_registry((bad,))
    try:
        registry.validate()
    except RegistryError as error:
        assert "probe_broken" in str(error) and "probe_missing" in str(error)
    else:
        raise AssertionError("ожидалась ошибка реестра")
