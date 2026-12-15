"""Расписание и логика матча для `match_events`."""
from __future__ import annotations


def get_creeps(minute: int, knowledge: dict) -> dict:
    creeps_rules = knowledge.get("creeps", [])
    current = {"melee": 3, "ranged": 1, "siege": False}
    for rule in creeps_rules:
        if minute >= rule.get("from_minute", 0):
            current = {
                "melee": rule.get("melee", 3),
                "ranged": rule.get("ranged", 1),
                "siege": bool(rule.get("siege", False)),
            }
    return current


def get_upcoming(now: float, knowledge: dict, window: float = 60.0) -> list[dict]:
    events_rules = knowledge.get("events", [])
    upcoming = []
    for ev in events_rules:
        interval = float(ev.get("interval", 120))
        n = int(now // interval)
        for i in (n, n + 1):
            trigger_at = int(i * interval)
            if trigger_at >= now and (trigger_at - now) <= window:
                upcoming.append(
                    {
                        "id": str(ev.get("id", "event")),
                        "title": str(ev.get("title", "Событие")),
                        "seconds_left": round(trigger_at - now, 1),
                        "level": str(ev.get("level", "info")),
                        "sound": str(ev.get("sound", "rune")),
                        "trigger_at": trigger_at,
                    }
                )
    upcoming.sort(key=lambda x: x["seconds_left"])
    return upcoming
