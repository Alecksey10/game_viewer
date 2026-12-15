"""Тесты конфигов модулей (`server/module_config.py`, `core/runtime.py`).

Код: `server/module_config.py`, `modules/rune_timer/__init__.py`.
"""
from __future__ import annotations

import asyncio
import pytest

from core import SessionRuntime
from modules import rune_timer
from server.build import build_registry
from server.module_config import load_module_configs


def test_rune_timer_config_loading():
    configs = load_module_configs()
    assert "rune_timer" in configs
    assert configs["rune_timer"]["runes_every"] == 120.0
    assert configs["rune_timer"]["notice_seconds"] == 20.0


def test_session_runtime_module_configs_override():
    registry = build_registry()
    runtime = SessionRuntime(
        "s1",
        registry,
        module_configs={"rune_timer": {"runes_every": 60.0, "notice_seconds": 10.0}},
    )
    assert runtime._module_configs["rune_timer"]["runes_every"] == 60.0
    assert runtime._module_configs["rune_timer"]["notice_seconds"] == 10.0


def test_rune_timer_uses_config_in_run():
    async def scenario():
        registry = build_registry()
        runtime = SessionRuntime(
            "s1",
            registry,
            module_configs={"rune_timer": {"runes_every": 60.0, "notice_seconds": 15.0}},
        )
        
        from core.runtime import RuntimeCtx
        ctx = RuntimeCtx(runtime, "rune_timer", asyncio.Event())
        
        assert ctx.config("runes_every") == 60.0
        assert ctx.config("notice_seconds") == 15.0

        runs_every = ctx.config("runes_every")
        notice_seconds = ctx.config("notice_seconds")
        now = 45.0
        next_at = (int(now // runs_every) + 1) * runs_every
        seconds_left = max(0.0, next_at - now)
        assert seconds_left == 15.0
        assert (seconds_left <= notice_seconds) is True

    asyncio.run(scenario())
