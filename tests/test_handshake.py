"""Тесты CLI модулей, рукопожатия и манифеста клиента на проводе.

Код: `client/cli/modules.py`, `infra/api.py` (`handshake`, `_handle`),
`client/logic/core.py`; документация — `requirements/modules.md` § 12.
"""
from __future__ import annotations

import asyncio
import json
import sys
from contextlib import suppress

import pytest

from client import config
from client.cli.modules import main
from client.logic.core import ClientCore
from core import compat
from infra.api import _handle, handshake
from server.build import build_registry


@pytest.fixture(autouse=True)
def isolated_config(tmp_path):
    config.use_config(tmp_path / "client.json")
    yield
    config._ACTIVE = None


def test_cli_list_and_info(capsys):
    assert main(["list", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    ids = {row["id"] for row in payload["modules"]}
    assert {"screen", "clock"} <= ids

    assert main(["info", "clock", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["kind"] == "computed" and info["manifest"]["output"]["clock"] == "string"

    assert main(["info", "нет_такого"]) == 1


def test_cli_enable_disable_pin_and_add_path(tmp_path, capsys):
    folder = tmp_path / "mods"
    folder.mkdir()
    (folder / "probe_cli.py").write_text(
        "from core import Contract, define, shapes\n"
        "from client.logic.tickers import Ticker\n"
        "module = define(Contract(id='probe_cli', kind='client', version=2,\n"
        "                         needs=(), output=shapes.object_(v=shapes.any_())))\n"
        "ticker = Ticker('probe_cli', 1.0)\n",
        encoding="utf-8",
    )
    assert main(["add", str(folder)]) == 0
    assert str(folder) in config.modules_config()["paths"]

    assert main(["enable", "probe_cli"]) == 0
    assert "probe_cli" in config.modules_config()["enabled"]
    assert main(["disable", "probe_cli"]) == 0
    assert "probe_cli" in config.modules_config()["disabled"]

    assert main(["pin", "probe_cli", "2"]) == 0
    assert config.modules_config()["pins"] == {"probe_cli": 2}
    assert main(["unpin", "probe_cli"]) == 0
    assert config.modules_config()["pins"] == {}

    assert main(["remove", "probe_cli"]) == 0
    assert "probe_cli" in config.modules_config()["disabled"]


def test_cli_scaffold_writes_loadable_module(tmp_path, capsys):
    folder = tmp_path / "mods"
    assert main(["scaffold", "probe_new", "--dir", str(folder)]) == 0
    path = folder / "probe_new" / "__init__.py"
    assert path.exists() and (folder / "probe_new" / "data").is_dir()
    assert path.read_text(encoding="utf-8").count("parse=parse") == 1
    assert main(["scaffold", "probe_new", "--dir", str(folder)]) == 2

    from client import catalog

    found = catalog.scan_paths([folder])
    assert [entry.id for entry in found["entries"]] == ["probe_new"]
    assert found["problems"] == []

    assert main(["scaffold", "probe_tick_new", "--kind", "client", "--dir", str(folder)]) == 0
    found = catalog.scan_paths([folder])
    entry = next(item for item in found["entries"] if item.id == "probe_tick_new")
    assert entry.has_ticker


def test_cli_verify_reports_unreachable_server(tmp_path, capsys):
    code = main(["verify", "--server", "127.0.0.1:1", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["verdicts"] == []
    assert "сервер" in payload["error"]


def test_cli_doctor_reports_checks(capsys):
    code = main(["doctor", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert {"checks", "problems"} <= set(payload)
    assert any(check["name"] == "python" for check in payload["checks"])
    assert code in (0, 1)


def test_gui_verify_reports_unreachable_server():
    from client.gui import modules_page

    result = asyncio.run(modules_page.verify('127.0.0.1:1'))
    assert result['ok'] is False
    assert 'сервер' in result['error']
    assert result['modules']


def test_handshake_filters_incompatible_halves():
    registry = build_registry()
    first = {
        "handlers": ["screen", "minimap"],
        "events": ["hero_color_notes", "time"],
        "cases": ["gank"],
        "modules": [
            {"id": "screen", "kind": "requested", "version": 1,
             "hash": registry.contracts()["screen"].hash()},
            {"id": "hero_color_notes", "kind": "client", "version": 2, "hash": "x"},
            {"id": "time", "kind": "client", "version": 1,
             "hash": registry.contracts()["time"].hash()},
        ],
    }
    handlers, events, verdicts, replies = handshake(registry, first)
    assert handlers == ["screen"]
    assert events == ["time"]
    statuses = {item["id"]: item["status"] for item in verdicts}
    assert statuses["screen"] == "ok"
    assert statuses["hero_color_notes"] == "client_too_new"
    assert statuses["minimap"] == "missing_on_client"
    assert replies and replies[0]["type"] == "notify"


def test_handshake_without_manifest_keeps_everything():
    registry = build_registry()
    first = {"handlers": ["screen"], "events": ["time"], "cases": ["gank"]}
    handlers, events, verdicts, replies = handshake(registry, first)
    assert (handlers, events, verdicts, replies) == (["screen"], ["time"], [], [])


class FakeTransport:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def push_event(self, message: dict) -> None:
        self.events.append(message)


def test_handle_drops_event_with_wrong_version():
    async def scenario():
        registry = build_registry()
        transport = FakeTransport()
        wrong = {"type": "event", "id": "time", "seq": 1, "v": 9, "payload": {"now": 1.0}}
        replies = await _handle(transport, "s1", wrong, registry)
        assert replies[0]["code"] == "module_event"
        assert transport.events == []

        good = {"type": "event", "id": "time", "seq": 2, "v": 1, "payload": {"now": 1.0}}
        assert await _handle(transport, "s1", good, registry) == []
        assert transport.events[0]["id"] == "time"

    asyncio.run(scenario())


def test_handle_drops_event_with_bad_shape():
    async def scenario():
        registry = build_registry()
        transport = FakeTransport()
        bad = {"type": "event", "id": "hero_color_notes", "seq": 1, "payload": {"rev": 1}}
        replies = await _handle(transport, "s1", bad, registry)
        assert replies and "форме" in replies[0]["message"]
        assert transport.events == []

    asyncio.run(scenario())


class FakeLink:
    def __init__(self) -> None:
        self.capabilities = None
        self.versions: list[tuple[str, int]] = []
        self.queue: asyncio.Queue = asyncio.Queue()

    async def connect(self, capabilities, cases):
        self.capabilities = capabilities

    async def send_event(self, module_id, payload, version=None):
        self.versions.append((module_id, version))

    async def send_response(self, *args, **kwargs):
        return None

    async def send_command(self, *args, **kwargs):
        return None

    async def receive(self):
        while True:
            yield await self.queue.get()


class FakeWs:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, data):
        self.sent.append(json.loads(data))

    async def close(self):
        return None


def test_ws_link_register_sends_protocol_and_manifest(monkeypatch):
    from client.logic.ws_link import WsClientLink

    ws = FakeWs()

    class FakeWebsockets:
        @staticmethod
        async def connect(url):
            return ws

    monkeypatch.setitem(sys.modules, 'websockets', FakeWebsockets)
    link = WsClientLink('ws://server:8000/link', 's1')
    manifest = [{'id': 'screen', 'version': 1, 'hash': 'sha256:1'}]
    asyncio.run(
        link.connect(
            {'protocol': 2, 'events': ['time'], 'handlers': ['screen'], 'modules': manifest},
            ['gank'],
        )
    )
    register = ws.sent[0]
    assert register['type'] == 'register'
    assert register['protocol'] == 2
    assert register['modules'] == manifest
    assert register['handlers'] == ['screen']


def test_client_manifest_and_registered_state():
    import modules

    async def scenario():
        link = FakeLink()
        core = ClientCore(
            link,
            handlers=modules.client_handlers(capture=None),
            tickers=modules.client_tickers(),
            contracts={"hero_color_notes": modules.hero_color_notes.module.contract},
            sources=(("hero_color_notes", {"rev": 0, "overrides": {}, "refresh": []}),),
        )
        task = asyncio.create_task(core.run())
        for _ in range(10):
            await asyncio.sleep(0)
        capabilities = link.capabilities
        assert capabilities["protocol"] == compat.PROTOCOL
        manifest = {item["id"]: item for item in capabilities["modules"]}
        assert manifest["screen"]["version"] == 1
        assert manifest["screen"]["hash"].startswith("sha256:")
        assert manifest["time"]["kind"] == "client"
        assert link.versions == [("hero_color_notes", 1)]

        verdicts = [{"id": "screen", "status": "ok"}, {"id": "time", "status": "client_too_old"}]
        link.queue.put_nowait({"type": "registered", "protocol": 2, "server": [], "verdicts": verdicts})
        for _ in range(10):
            await asyncio.sleep(0)
        assert core.state.modules["verdicts"] == verdicts
        assert any("модули не совпали" in text for text in core.state.notifications)
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_strict_policy_stops_client_on_mismatch(tmp_path):
    config.use_config(tmp_path / "client.json")
    config.save_modules({"policy": "strict"})

    async def scenario():
        link = FakeLink()
        core = ClientCore(link, handlers=[], tickers=[])
        task = asyncio.create_task(core.run())
        for _ in range(10):
            await asyncio.sleep(0)
        link.queue.put_nowait(
            {
                "type": "registered",
                "protocol": compat.PROTOCOL,
                "server": [],
                "verdicts": [{"id": "screen", "status": "client_too_old"}],
            }
        )
        with pytest.raises(RuntimeError, match="рукопожатие"):
            await task

    asyncio.run(scenario())


def test_warn_policy_keeps_client_running():
    async def scenario():
        link = FakeLink()
        core = ClientCore(link, handlers=[], tickers=[])
        task = asyncio.create_task(core.run())
        for _ in range(10):
            await asyncio.sleep(0)
        link.queue.put_nowait(
            {
                "type": "registered",
                "protocol": compat.PROTOCOL,
                "server": [],
                "verdicts": [{"id": "screen", "status": "client_too_old"}],
            }
        )
        for _ in range(10):
            await asyncio.sleep(0)
        assert any("модули не совпали" in text for text in core.state.notifications)
        assert not task.done()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_handshake_reports_protocol_mismatch():
    registry = build_registry()
    contract = registry.contracts()["screen"]
    first = {
        "protocol": 99,
        "handlers": ["screen"],
        "events": [],
        "cases": [],
        "modules": [
            {"id": "screen", "kind": "requested", "version": 1, "hash": contract.hash()}
        ],
    }
    handlers, _, _, replies = handshake(registry, first)
    assert handlers == ["screen"]
    assert any("протокол" in reply["notice"]["text"] for reply in replies)


def test_link_hub_detach_keeps_newer_queue():
    from infra.api import LinkHub

    hub = LinkHub(transport=None)
    first = hub.attach("s1")
    second = hub.attach("s1")
    hub.detach("s1", first)
    assert hub._queues["s1"] is second
    hub.detach("s1", second)
    assert "s1" not in hub._queues
