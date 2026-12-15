"""Тесты модуля `match_events` и таблицы крипов со знаниями из `knowledge.json`.

Код: `modules/match_events/`
"""
from __future__ import annotations

import asyncio
import pytest

from core import SessionRuntime
from server.build import build_registry
from server.module_config import load_module_configs
from modules.match_events.schedule import get_creeps, get_upcoming


def test_match_events_schedule_creeps():
    knowledge = {
        "creeps": [
            {"from_minute": 0, "melee": 3, "ranged": 1, "siege": False},
            {"from_minute": 10, "melee": 4, "ranged": 1, "siege": False},
            {"from_minute": 30, "melee": 5, "ranged": 1, "siege": True},
        ]
    }
    assert get_creeps(4, knowledge) == {"melee": 3, "ranged": 1, "siege": False}
    assert get_creeps(14, knowledge) == {"melee": 4, "ranged": 1, "siege": False}
    assert get_creeps(29, knowledge) == {"melee": 4, "ranged": 1, "siege": False}
    assert get_creeps(30, knowledge) == {"melee": 5, "ranged": 1, "siege": True}


def test_match_events_schedule_upcoming():
    knowledge = {
        "events": [
            {"id": "rune", "title": "Руна", "interval": 120, "sound": "rune", "level": "info"},
            {"id": "catapult", "title": "Катапульта", "interval": 300, "sound": "catapult", "level": "warning"},
        ]
    }
    # at minute 4:40 = 280 seconds.
    # Rune at 300s (280s left = 20s). Catapult at 300s.
    upcoming = get_upcoming(280.0, knowledge, window=60.0)
    assert len(upcoming) >= 1
    assert upcoming[0]["trigger_at"] == 300
    assert upcoming[0]["seconds_left"] == 20.0


def test_match_events_module_execution():
    async def scenario():
        registry = build_registry()
        runtime = SessionRuntime("s1", registry)
        
        from core.runtime import RuntimeCtx
        from modules import match_events
        ctx = RuntimeCtx(runtime, "match_events", asyncio.Event())
        
        # Test config & schedule
        creeps = get_creeps(4, {"creeps": ctx.config("creeps", match_events.config_defaults["creeps"])})
        assert creeps["melee"] == 3
        assert creeps["ranged"] == 1

        creeps_14 = get_creeps(14, {"creeps": ctx.config("creeps", match_events.config_defaults["creeps"])})
        assert creeps_14["melee"] == 4

    asyncio.run(scenario())
