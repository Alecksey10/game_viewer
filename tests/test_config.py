"""Тесты адреса сервера у клиента: разбор, приоритет источников и смена на лету.

Код: `client/config.py`, `client/logic/ws_link.py`, `client/gui/web.py`.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from client import config
from client.gui.web import create_view
from client.logic.state import ClientState
from client.logic.ws_link import WsClientLink


def test_normalize_accepts_ip_host_port_and_url():
    assert config.normalize("192.168.1.10") == "ws://192.168.1.10:8000/link"
    assert config.normalize(" 192.168.1.10:9000 ") == "ws://192.168.1.10:9000/link"
    assert config.normalize("192.168.1.10", 9000) == "ws://192.168.1.10:9000/link"
    assert config.normalize("ws://10.0.0.5:8000/link") == "ws://10.0.0.5:8000/link"
    assert config.normalize("http://10.0.0.5") == "ws://10.0.0.5:8000/link"
    assert config.normalize("wss://dota.local/hud") == "wss://dota.local:8000/hud"
    assert config.normalize("[::1]:9000") == "ws://[::1]:9000/link"


def test_normalize_rejects_empty_and_bad_port():
    with pytest.raises(ValueError):
        config.normalize("   ")
    with pytest.raises(ValueError):
        config.normalize("10.0.0.5:not-a-port")


def test_resolve_prefers_cli_then_env_then_file(tmp_path, monkeypatch):
    path = tmp_path / "client.json"
    monkeypatch.setattr(config, "config_paths", lambda: [path])
    monkeypatch.delenv("SERVER_URL", raising=False)
    assert config.resolve() == config.DEFAULT_URL

    path.write_text('{"server": "10.0.0.2:9000"}', encoding="utf-8")
    assert config.resolve() == "ws://10.0.0.2:9000/link"

    monkeypatch.setenv("SERVER_URL", "10.0.0.3")
    assert config.resolve() == "ws://10.0.0.3:8000/link"
    assert config.resolve("10.0.0.4", 7000) == "ws://10.0.0.4:7000/link"


def test_broken_config_file_is_ignored(tmp_path, monkeypatch):
    path = tmp_path / "client.json"
    monkeypatch.setattr(config, "config_paths", lambda: [path])
    monkeypatch.delenv("SERVER_URL", raising=False)
    path.write_text("{ не json", encoding="utf-8")
    assert config.resolve() == config.DEFAULT_URL
    path.write_text('{"server": ""}', encoding="utf-8")
    assert config.resolve() == config.DEFAULT_URL


def test_save_keeps_other_keys_and_roundtrips(tmp_path, monkeypatch):
    path = tmp_path / "client.json"
    monkeypatch.setattr(config, "config_paths", lambda: [path])
    monkeypatch.delenv("SERVER_URL", raising=False)
    path.write_text('{"gui_port": 8765}', encoding="utf-8")
    assert config.save("ws://10.0.0.9:8000/link") == path
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"gui_port": 8765, "server": "ws://10.0.0.9:8000/link"}
    assert config.resolve() == "ws://10.0.0.9:8000/link"


def test_from_argv_reads_server_flags():
    assert config.from_argv([]) == config.resolve()
    assert config.from_argv(["--server", "10.0.0.7"]) == "ws://10.0.0.7:8000/link"
    assert config.from_argv(["--server", "10.0.0.7", "--server-port", "9000"]) == (
        "ws://10.0.0.7:9000/link"
    )


def test_link_switches_address():
    async def scenario():
        link = WsClientLink("ws://old:8000/link", "s1")
        assert link.url == "ws://old:8000/link"
        await link.set_url("ws://new:8000/link")
        assert link.url == "ws://new:8000/link"

    asyncio.run(scenario())


def test_view_shows_server_address():
    view = create_view(ClientState().snapshot(), "ws://10.0.0.5:8000/link")
    assert view["server"] == "ws://10.0.0.5:8000/link"
    assert view["palette"]
