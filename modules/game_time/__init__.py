"""`game_time` — время игры: тикер клиента, поправленный часами HUD.

Выход `{now, clock, paused}`. `now` — секунды игры от последнего чтения часов,
`paused` — часы на снимках не меняются, время стоит. Правило — `requirements/modules.md` § 8.
"""
from __future__ import annotations

from core import Contract, EventKind, define, shapes

# Часы HUD идут по секунде. Если новое чтение не меняет значение дольше
# `PAUSE_AFTER`, игра на паузе; тикер заполняет не больше `MAX_FILL` секунд.
PAUSE_AFTER = 2.0
MAX_FILL = 2.0
# Публиковать только заметное изменение: тикер приходит раз в секунду.
PUBLISH_STEP = 0.1


def format_clock(seconds: float) -> str:
    """Секунды игры → «MM:SS»."""
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


async def run(inbox, ctx) -> None:
    hud: float | None = None
    last_version: int | None = None
    anchor_tick: float | None = None
    changed_at: float | None = None
    paused = False
    frozen_now: float | None = None
    last_published: float | None = None
    last_paused: bool | None = None
    async for event in inbox:
        if event.kind is EventKind.EXPIRE:
            continue
        clock = ctx.get("clock")
        ticker = ctx.get("time")
        if clock is None or ticker is None:
            continue
        tick = float(ticker.value["now"])
        wall = ctx.now()
        if clock.version != last_version:
            last_version = clock.version
            value = float(clock.value["minutes"] * 60 + clock.value["seconds"])
            if hud is None or value != hud:
                hud = value
                anchor_tick = tick
                changed_at = wall
                paused = False
                frozen_now = None
        if hud is None:
            if last_published is None or abs(tick - last_published) >= PUBLISH_STEP:
                last_published = tick
                last_paused = False
                ctx.publish({"now": tick, "clock": format_clock(tick), "paused": False})
            continue
        if not paused and changed_at is not None and wall - changed_at > PAUSE_AFTER:
            paused = True
            frozen_now = last_published if last_published is not None else hud
            frozen_now = min(frozen_now, hud + MAX_FILL)
        if paused:
            now = frozen_now if frozen_now is not None else hud
        else:
            now = hud + min(max(tick - (anchor_tick or tick), 0.0), MAX_FILL)
        if (
            not paused
            and last_published is not None
            and abs(now - last_published) < PUBLISH_STEP
            and paused == last_paused
        ):
            continue
        last_published = now
        last_paused = paused
        ctx.publish({"now": round(now, 1), "clock": format_clock(now), "paused": paused})


module = define(
    Contract(
        id="game_time",
        kind="computed",
        version=1,
        needs=("clock 3..", "time 1..1"),
        output=shapes.object_(
            now=shapes.number(), clock=shapes.string(), paused=shapes.boolean()
        ),
        ttl=2.0,
        latency="fast",
    ),
    run,
)

# Отображение: схема карточки модуля живёт в самом модуле (не в GUI).
CARD_SCHEMA = {
    "module_id": "game_time",
    "title": "Время игры (с поправкой)",
    "fields": [
        {"key": "clock", "label": "Время"},
        {"key": "paused", "label": "Пауза", "format": "yes_no"},
    ],
}
