"""Тесты локальных настроек модулей клиента и сообщения `ready`.

Код: `client/config.py`, `client/catalog/`, `modules/screen.py`,
`infra/api.py` (`_handle`), `client/logic/core.py`; документация —
`requirements/modules.md` § 2 и § 12.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

import modules
from client import catalog, config
from client.capture.base import Frame
from client.cli.modules import main
from client.logic.core import ClientCore
from infra.api import _handle
from server.build import build_registry


@pytest.fixture(autouse=True)
def isolated_config(tmp_path):
    config.use_config(tmp_path / "client.json")
    yield
    config._ACTIVE = None


MODULE_WITH_HANDLER = '''"""Тестовый requested-модуль `{id}`."""
from __future__ import annotations

from core import Contract, define, shapes

module = define(
    Contract(
        id="{id}",
        kind="requested",
        version=1,
        needs=(),
        output=shapes.object_(value=shapes.any_()),
    )
)


class Handler:
    id = "{id}"
    options = {{"delay": 0.0}}

    def __init__(self, capture) -> None:
        self._capture = capture

    def run(self, params=None):
        return None
'''


def test_config_options_roundtrip_and_garbage_is_ignored(tmp_path):
    assert config.module_options("screen") == {}
    path = config.set_module_option("screen", "delay", 0.5)
    assert path == tmp_path / "client.json"
    assert config.module_options("screen") == {"delay": 0.5}

    config.save_modules({**config.modules_config(), "options": {"screen": "не словарь"}})
    assert config.module_options("screen") == {}
    assert config.modules_config()["options"] == {}

    config.set_module_option("screen", "delay", 0.5)
    assert config.remove_module_option("screen", "delay") is True
    assert config.module_options("screen") == {}
    assert config.remove_module_option("screen", "delay") is False


def test_catalog_applies_local_options_to_handler(tmp_path):
    folder = tmp_path / "mods"
    folder.mkdir()
    (folder / "probe_opt.py").write_text(
        MODULE_WITH_HANDLER.format(id="probe_opt"), encoding="utf-8"
    )
    config.set_module_option("probe_opt", "delay", 0.75)

    found = catalog.scan_paths([folder])
    selected, problems = catalog.resolve(found["entries"])
    assert problems == []
    entry = selected["probe_opt"]
    assert entry.options == {"delay": 0.75}
    assert entry.row()["options"] == {"delay": 0.75}

    halves = catalog.build(selected, capture=None)
    assert halves["handlers"][0].settings == {"delay": 0.75}


def test_cli_option_get_set_and_remove(capsys):
    assert main(["option", "screen"]) == 0
    output = capsys.readouterr().out
    assert "delay = 0.0" in output and "min_interval = 0.0" in output

    assert main(["option", "screen", "delay", "0.4"]) == 0
    capsys.readouterr()
    assert config.module_options("screen") == {"delay": 0.4}
    assert main(["option", "screen", "delay", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == 0.4

    assert main(["option", "screen", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["options"]["delay"] == 0.4
    assert payload["local"] == {"delay": 0.4}

    assert main(["option", "screen", "delay", "--remove"]) == 0
    assert config.module_options("screen") == {}
    assert main(["option", "screen", "delay", "--remove"]) == 1
    assert main(["option", "нет_такого"]) == 1


def test_screen_handler_honours_delay_and_min_interval():
    from modules import screen as screen_module

    class Capture:
        def __init__(self) -> None:
            self.calls = 0

        def grab(self, region=None):
            self.calls += 1
            return Frame(2, 2, b"png")

    now = [100.0]
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(round(seconds, 6))
        now[0] += seconds

    capture = Capture()
    handler = screen_module.Handler(capture, clock=lambda: now[0], sleep=sleep)
    handler.settings = {"delay": 0.5, "min_interval": 2.0}

    handler.run()
    assert capture.calls == 1
    assert slept == [0.5]

    now[0] = 100.6  # с прошлого захвата прошло 0.1 с: ждём остаток интервала
    handler.run()
    assert capture.calls == 2
    assert slept == [0.5, 0.5, 1.4]

    # мусор и отрицательные значения не добавляют задержек
    handler.settings = {"delay": "abc", "min_interval": -5}
    handler.run()
    assert capture.calls == 3
    assert len(slept) == 3


class FakeTransport:
    def __init__(self) -> None:
        self.values: list[dict] = []

    async def push_value(self, message: dict) -> None:
        self.values.append(message)


def test_handle_ready_puts_bus_event_with_dependents():
    async def scenario():
        registry = build_registry()
        transport = FakeTransport()
        message = {"type": "ready", "id": "screen", "request_id": "r1", "at": 10.5}
        assert await _handle(transport, "s1", message, registry) == []
        assert transport.values == [
            {
                "kind": "ready",
                "session_id": "s1",
                "id": "screen",
                "request_id": "r1",
                "at": 10.5,
                "dependents": sorted(registry.dependents("screen")),
            }
        ]
        assert "clock" in transport.values[0]["dependents"]

        unknown = {"type": "ready", "id": "нет_такого", "request_id": "r2"}
        replies = await _handle(transport, "s1", unknown, registry)
        assert replies[0]["code"] == "module_ready"
        assert len(transport.values) == 1

        wrong_kind = {"type": "ready", "id": "time", "request_id": "r3", "v": 1}
        replies = await _handle(transport, "s1", wrong_kind, registry)
        assert replies[0]["code"] == "module_ready"

        wrong_version = {"type": "ready", "id": "screen", "request_id": "r4", "v": 9}
        replies = await _handle(transport, "s1", wrong_version, registry)
        assert "версии" in replies[0]["message"]
        assert len(transport.values) == 1

    asyncio.run(scenario())


def test_client_sends_ready_before_response():
    class FakeLink:
        def __init__(self) -> None:
            self.sent: list[tuple] = []

        async def send_ready(self, module_id, request_id, version=None, at=None):
            self.sent.append(("ready", module_id, request_id, version))

        async def send_response(self, request_id, ok, payload=None, error=None):
            self.sent.append(("response", request_id, ok))

    class Handler:
        id = "screen"

        def run(self, params=None):
            return Frame(2, 2, b"png")

    async def scenario():
        handler = Handler()
        link = FakeLink()
        core = ClientCore(
            link,
            handlers=[handler],
            contracts={"screen": modules.screen.module.contract},
        )
        await core._handle_request(
            {"type": "request", "request_id": "r1", "id": "screen", "params": {}}
        )
        assert [item[0] for item in link.sent] == ["ready", "response"]
        assert link.sent[0][1:] == ("screen", "r1", 1)
        assert link.sent[1][1:] == ("r1", True)
        assert core.state.image == b"png"

    asyncio.run(scenario())


def test_client_state_records_ready():
    from client.logic.state import ClientState

    state = ClientState()
    state.set_ready("screen", 5.0, ["clock", "player_colors"])
    assert state.ready["screen"] == {
        "at": 5.0,
        "dependents": ["clock", "player_colors"],
    }
    assert state.snapshot()["ready"]["screen"]["dependents"] == ["clock", "player_colors"]
