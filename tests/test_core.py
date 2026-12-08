"""Тесты ядра: требования, реестр, шина, экземпляры run, запросы и повторный запрос."""
from __future__ import annotations

import asyncio

import modules
from core import (
    Contract,
    Event,
    EventKind,
    Inbox,
    Need,
    Registry,
    RegistryError,
    SessionRuntime,
    Unsatisfied,
    define,
    jsonable,
    shapes,
)


def client_module(module_id: str = "time", version: int = 1, ttl: float | str = 2.0):
    return define(
        Contract(
            id=module_id,
            kind="client",
            needs=(),
            output=shapes.number(),
            ttl=ttl,
            latency="fast",
            version=version,
        )
    )


def computed_module(module_id: str, needs, run, ttl: float = 10.0, version: int = 1):
    return define(
        Contract(
            id=module_id,
            kind="computed",
            needs=tuple(needs),
            output=shapes.number(),
            ttl=ttl,
            latency="fast",
            version=version,
        ),
        run,
    )


def requested_module(module_id: str, parse=None, ttl: float = 0.05):
    return define(
        Contract(
            id=module_id,
            kind="requested",
            needs=(),
            output=shapes.object_(image=shapes.string()),
            ttl=ttl,
            latency="network",
        ),
        parse=parse,
    )


async def publish_zero(inbox, ctx):
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        ctx.publish(0)


async def drain() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


def expect_registry_error(fn) -> None:
    try:
        fn()
    except RegistryError:
        return
    raise AssertionError("ожидалась ошибка реестра")


def test_need_parses_range():
    need = Need.parse("time 1..2")
    assert (need.id, need.since, need.until) == ("time", 1, 2)
    assert need.accepts(1) and need.accepts(2) and not need.accepts(3)
    assert Need.parse("time").accepts(42)
    assert Need.parse("time 2..").accepts(7) and not Need.parse("time 2..").accepts(1)


def test_contract_normalizes_needs():
    contract = Contract(id="b", kind="computed", needs=("a 1..1",), output=shapes.number())
    assert contract.needs == (Need("a", 1, 1),)


def test_registry_allows_forward_reference():
    registry = Registry()
    registry.register(computed_module("b", ["a 1..1"], publish_zero))
    registry.register(client_module("a"))
    registry.validate()
    assert registry.order(["b"]) == ["a", "b"]


def test_registry_rejects_unknown_need():
    registry = Registry()
    registry.register(computed_module("b", ["a"], publish_zero))
    expect_registry_error(registry.validate)


def test_registry_rejects_version_out_of_range():
    registry = Registry()
    registry.register(client_module("a", version=2))
    registry.register(computed_module("b", ["a 1..1"], publish_zero))
    expect_registry_error(registry.validate)


def test_registry_rejects_empty_range():
    registry = Registry()
    registry.register(client_module("a"))
    expect_registry_error(
        lambda: registry.register(computed_module("b", ["a 2..1"], publish_zero))
    )


def test_registry_rejects_self_reference():
    registry = Registry()
    expect_registry_error(
        lambda: registry.register(computed_module("b", ["b 1..1"], publish_zero))
    )


def test_registry_rejects_cycle():
    registry = Registry()
    registry.register(computed_module("b", ["c 1..1"], publish_zero))
    registry.register(computed_module("c", ["b 1..1"], publish_zero))
    expect_registry_error(registry.validate)


def test_registry_rejects_computed_without_run():
    registry = Registry()
    expect_registry_error(
        lambda: registry.register(
            define(Contract(id="b", kind="computed", needs=(), output=shapes.number()))
        )
    )


def test_registry_rejects_client_with_run():
    registry = Registry()
    expect_registry_error(
        lambda: registry.register(
            define(
                Contract(id="a", kind="client", needs=(), output=shapes.number()),
                publish_zero,
            )
        )
    )


def test_registry_rejects_computed_without_needs():
    registry = Registry()
    expect_registry_error(
        lambda: registry.register(
            define(
                Contract(id="b", kind="computed", needs=(), output=shapes.number()),
                publish_zero,
            )
        )
    )


def test_registry_rejects_duplicate_id():
    registry = Registry()
    registry.register(client_module("a"))
    expect_registry_error(lambda: registry.register(client_module("a")))


def test_registry_rejects_bad_ttl():
    registry = Registry()
    expect_registry_error(lambda: registry.register(client_module("a", ttl=0)))


def test_order_and_closure():
    registry = Registry()
    registry.register(client_module("a"))
    registry.register(computed_module("b", ["a"], publish_zero))
    registry.register(computed_module("c", ["b 1..1"], publish_zero))
    assert registry.order(["c"]) == ["a", "b", "c"]
    assert registry.closure(["c"]) == {"a", "b", "c"}


def test_inbox_coalesces_updates():
    async def scenario():
        inbox = Inbox()
        inbox.push(Event(EventKind.READY, "x"))
        inbox.push(Event(EventKind.UPDATE, "a"))
        inbox.push(Event(EventKind.UPDATE, "a"))
        inbox.push(Event(EventKind.UPDATE, "b"))
        inbox.close()
        events = [event async for event in inbox]
        assert [event.kind for event in events] == [
            EventKind.READY,
            EventKind.UPDATE,
            EventKind.UPDATE,
        ]
        assert [event.id for event in events] == ["x", "a", "b"]

    asyncio.run(scenario())


def test_computed_starts_after_dependency():
    async def scenario():
        registry = Registry()
        registry.register(client_module("a"))

        async def run_b(inbox, ctx):
            async for event in inbox:
                if event.kind is EventKind.EXPIRE:
                    continue
                source = ctx.get("a")
                if source is None:
                    continue
                ctx.publish(source.value * 2)

        registry.register(computed_module("b", ["a 1..1"], run_b))
        runtime = SessionRuntime("s", registry, capabilities={"a"})
        runtime.activate(["b"])
        assert runtime.value("b") is None
        runtime.client_event("a", 2)
        await drain()
        assert runtime.value("b") is not None
        assert runtime.value("b").value == 4
        runtime.stop()

    asyncio.run(scenario())


def test_update_reaches_dependent():
    async def scenario():
        registry = Registry()
        registry.register(client_module("a"))
        seen: list[EventKind] = []

        async def run_b(inbox, ctx):
            async for event in inbox:
                seen.append(event.kind)
                ctx.publish(0)

        registry.register(computed_module("b", ["a"], run_b))
        runtime = SessionRuntime("s", registry, capabilities={"a"})
        runtime.activate(["b"])
        runtime.client_event("a", 1)
        await drain()
        runtime.client_event("a", 2)
        await drain()
        assert seen[0] is EventKind.READY
        assert seen[1] is EventKind.UPDATE
        runtime.stop()

    asyncio.run(scenario())


def test_expire_reaches_dependent():
    async def scenario():
        registry = Registry()
        registry.register(client_module("a", ttl=0.05))
        seen: list[EventKind] = []

        async def run_b(inbox, ctx):
            async for event in inbox:
                seen.append(event.kind)
                if event.kind is not EventKind.EXPIRE:
                    ctx.publish(0)

        registry.register(computed_module("b", ["a"], run_b))
        runtime = SessionRuntime("s", registry, capabilities={"a"})
        runtime.activate(["b"])
        runtime.client_event("a", 1)
        await asyncio.sleep(0.15)
        assert EventKind.EXPIRE in seen
        runtime.stop()

    asyncio.run(scenario())


def test_expire_notifies_listener():
    async def scenario():
        registry = Registry()
        registry.register(client_module("a", ttl=0.05))
        seen: list[tuple[str, int]] = []
        runtime = SessionRuntime(
            "s",
            registry,
            capabilities={"a"},
            on_expire=lambda module_id, view: seen.append((module_id, view.value)),
        )
        runtime.activate(["a"])
        assert runtime.client_event("a", 1) is True
        await asyncio.sleep(0.1)
        assert seen == [("a", 1)]
        runtime.stop()

    asyncio.run(scenario())


def test_client_event_without_subscription_is_dropped():
    registry = Registry()
    registry.register(client_module("a"))
    runtime = SessionRuntime("s", registry)
    assert runtime.client_event("a", 1) is False


def test_wrong_shape_is_rejected():
    async def scenario():
        registry = Registry()
        registry.register(client_module("a"))

        async def run_bad(inbox, ctx):
            async for event in inbox:
                if event.kind is EventKind.EXPIRE:
                    continue
                ctx.publish("не число")

        registry.register(computed_module("bad", ["a"], run_bad))
        runtime = SessionRuntime("s", registry, capabilities={"a"})
        runtime.activate(["bad"])
        runtime.client_event("a", 1)
        await drain()
        assert runtime.value("bad") is None
        runtime.stop()

    asyncio.run(scenario())


def test_run_restarts_after_failure():
    async def scenario():
        registry = Registry()
        registry.register(client_module("a"))
        attempts: list[int] = []

        async def run_flaky(inbox, ctx):
            async for event in inbox:
                if event.kind is EventKind.EXPIRE:
                    continue
                if not attempts:
                    attempts.append(1)
                    raise RuntimeError("boom")
                ctx.publish(1)
                return

        registry.register(computed_module("flaky", ["a"], run_flaky))
        runtime = SessionRuntime("s", registry, capabilities={"a"}, restart_delay=0.01)
        runtime.activate(["flaky"])
        runtime.client_event("a", 1)
        await asyncio.sleep(0.1)
        assert runtime.value("flaky") is not None
        runtime.stop()

    asyncio.run(scenario())


class FakeLink:
    def __init__(self, payloads) -> None:
        self.payloads = list(payloads)
        self.calls = 0
        self.requests: list[tuple[str, dict]] = []

    async def request(self, module_id, params=None):
        self.calls += 1
        self.requests.append((module_id, dict(params or {})))
        return self.payloads[min(self.calls - 1, len(self.payloads) - 1)]


def test_requested_module_parses_and_repeats_by_ttl():
    async def scenario():
        registry = Registry()
        registry.register(
            requested_module("shot", parse=lambda payload: {"image": payload["image"]})
        )
        link = FakeLink([{"image": "png"}])
        runtime = SessionRuntime("s", registry, link=link, capabilities={"shot"})
        runtime.activate(["shot"])
        await asyncio.sleep(0.2)
        assert link.calls >= 2
        assert runtime.value("shot") is not None
        assert runtime.value("shot").value["image"] == "png"
        runtime.stop()

    asyncio.run(scenario())


def test_requested_module_retries_when_unsatisfied():
    async def scenario():
        calls: list[int] = []

        def parse(payload):
            calls.append(1)
            if len(calls) == 1:
                raise Unsatisfied("не разобралось")
            return {"image": payload["image"]}

        registry = Registry()
        registry.register(requested_module("shot", parse=parse, ttl=5.0))
        link = FakeLink([{"image": "png"}])
        runtime = SessionRuntime(
            "s", registry, link=link, capabilities={"shot"}, request_backoff=0.01
        )
        runtime.activate(["shot"])
        await asyncio.sleep(0.1)
        assert link.calls >= 2
        assert runtime.value("shot") is not None
        runtime.stop()

    asyncio.run(scenario())


def test_requested_without_capability_is_not_sent():
    async def scenario():
        registry = Registry()
        registry.register(requested_module("shot", ttl=5.0))
        link = FakeLink([{"image": "png"}])
        runtime = SessionRuntime("s", registry, link=link, capabilities=set())
        runtime.activate(["shot"])
        await asyncio.sleep(0.02)
        assert link.calls == 0
        runtime.stop()

    asyncio.run(scenario())


def test_refresh_requests_again():
    async def scenario():
        registry = Registry()
        registry.register(
            requested_module("shot", parse=lambda payload: {"image": payload["image"]}, ttl=30.0)
        )
        refreshed: list[int] = []

        async def run_reader(inbox, ctx):
            async for event in inbox:
                if event.kind is EventKind.EXPIRE:
                    continue
                source = ctx.get("shot")
                if source is None:
                    continue
                ctx.publish(source.value["image"])
                if not refreshed:
                    refreshed.append(source.version)
                    ctx.refresh("shot")

        registry.register(computed_module("reader", ["shot 1..1"], run_reader))
        link = FakeLink([{"image": "first"}, {"image": "second"}])
        runtime = SessionRuntime(
            "s", registry, link=link, capabilities={"shot"}, request_backoff=0.01
        )
        runtime.activate(["reader"])
        await asyncio.sleep(0.1)
        assert link.calls >= 2
        assert runtime.value("shot").value["image"] == "second"
        runtime.stop()

    asyncio.run(scenario())


def heroes_client():
    return define(
        Contract(
            id="heroes",
            kind="client",
            needs=(),
            output=shapes.object_(
                heroes=shapes.array_(shapes.string()), confidence=shapes.number()
            ),
            ttl="session",
        )
    )


def screen_client():
    return define(
        Contract(
            id="screen",
            kind="client",
            needs=(),
            output=shapes.object_(
                image=shapes.bytes_(), width=shapes.integer(), height=shapes.integer()
            ),
            ttl=30.0,
        )
    )


class FrameColors:
    """Мок распознавания: цвет зависит от кадра, чтобы поймать лишний пересчёт."""

    def __init__(self) -> None:
        self.calls: list[bytes] = []

    def recognize(self, image: bytes) -> dict[str, str]:
        self.calls.append(image)
        return {"Lina": "blue" if image == b"first" else "red"}


def hero_colors_runtime(colors: FrameColors) -> SessionRuntime:
    registry = Registry()
    registry.register(heroes_client())
    registry.register(screen_client())
    registry.register(modules.hero_color_notes.module)
    registry.register(modules.hero_colors.module)
    runtime = SessionRuntime(
        "s",
        registry,
        capabilities={"screen"},
        services={"color_recognition": colors},
    )
    runtime.activate(["hero_colors"])
    return runtime


def test_hero_colors_determined_once_and_corrected_by_client():
    async def scenario():
        colors = FrameColors()
        runtime = hero_colors_runtime(colors)
        runtime.client_event("hero_color_notes", {"rev": 0, "overrides": {}, "refresh": []})
        runtime.client_event("heroes", {"heroes": ["Lina"], "confidence": 0.9})
        runtime.client_event("screen", {"image": b"first", "width": 4, "height": 4})
        await drain()
        assert runtime.value("hero_colors").value["colors"] == {"Lina": "blue"}
        assert colors.calls == [b"first"]

        # новый кадр с другим цветом — уже определённый герой не пересчитывается
        runtime.client_event("screen", {"image": b"second", "width": 4, "height": 4})
        await drain()
        assert runtime.value("hero_colors").value["colors"] == {"Lina": "blue"}
        assert colors.calls == [b"first"]

        # правка клиента важнее кадра и применяется сразу
        runtime.client_event(
            "hero_color_notes", {"rev": 1, "overrides": {"Lina": "brown"}, "refresh": []}
        )
        await drain()
        assert runtime.value("hero_colors").value["colors"] == {"Lina": "brown"}
        runtime.stop()

    asyncio.run(scenario())


def test_hero_colors_refresh_waits_for_new_frame():
    async def scenario():
        colors = FrameColors()
        runtime = hero_colors_runtime(colors)
        runtime.client_event("hero_color_notes", {"rev": 0, "overrides": {}, "refresh": []})
        runtime.client_event("heroes", {"heroes": ["Lina"], "confidence": 0.9})
        runtime.client_event("screen", {"image": b"first", "width": 4, "height": 4})
        await drain()
        assert runtime.value("hero_colors").value["colors"] == {"Lina": "blue"}

        # заказ на переизвлечение: старый кадр не читается повторно
        runtime.client_event(
            "hero_color_notes", {"rev": 1, "overrides": {}, "refresh": ["Lina"]}
        )
        await drain()
        assert runtime.value("hero_colors").value["colors"] == {}
        assert colors.calls == [b"first"]

        # цвет берётся только из нового кадра
        runtime.client_event("screen", {"image": b"second", "width": 4, "height": 4})
        await drain()
        assert runtime.value("hero_colors").value["colors"] == {"Lina": "red"}
        assert colors.calls == [b"first", b"second"]
        runtime.stop()

    asyncio.run(scenario())


def test_wire_jsonable_replaces_bytes():
    assert jsonable({"image": b"abc", "n": 1}) == {"image": "<3 байт>", "n": 1}
    assert jsonable([b"x", {"deep": bytearray(b"yy")}]) == ["<1 байт>", {"deep": "<2 байт>"}]
    assert jsonable("clock") == "clock"


def main() -> None:
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print("ok", test.__name__)


if __name__ == "__main__":
    main()
