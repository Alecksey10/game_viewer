"""Тесты одного стандарта уведомлений и отображения.

Стандарт: `requirements/client_ui.md` § 1–3.
"""
from __future__ import annotations

import asyncio

import modules
from client.gui.cards import build_cards
from client.gui.web import create_view
from client.logic.notifications import NoticeBoard
from client.logic.state import ClientState
from core import Notice, ValueView
from infra.engine import make_on_expire, make_on_value
from server.notices import build_rules


def test_notice_parse_accepts_string_mapping_and_object():
    assert Notice.parse("готово").as_dict() == {
        "level": "info",
        "source": "server",
        "text": "готово",
        "at": 0.0,
        "data": {},
    }
    parsed = Notice.parse({"level": "alert", "source": "gank", "text": "ганк", "data": {"n": 1}})
    assert (parsed.level, parsed.source, parsed.data) == ("alert", "gank", {"n": 1})
    notice = Notice("success", "probe", "ок")
    assert Notice.parse(notice) is notice


def test_notice_level_falls_back_to_info():
    assert Notice("critical", "x", "текст").level == "info"


def test_notice_board_dedupes_only_immediate_repeats():
    board = NoticeBoard(repeat_after=5.0)
    first = board.push(Notice("warning", "gank", "возможен ганк"), now=100.0)
    again = board.push(Notice("warning", "gank", "возможен ганк"), now=101.0)
    assert first is again
    assert len(board.recent()) == 1
    board.push(Notice("warning", "gank", "возможен ганк"), now=110.0)
    assert len(board.recent()) == 2
    assert board.recent()[-1].at == 110.0


def test_notice_board_keeps_limit_and_order():
    board = NoticeBoard(limit=3)
    for index in range(5):
        board.push(Notice("info", "client", f"n{index}"), now=float(index + 1))
    assert board.texts() == ["n2", "n3", "n4"]


def test_client_state_accepts_server_notice():
    state = ClientState()
    state.accept_notice(
        {
            "type": "notify",
            "notice": {
                "level": "alert",
                "source": "gank",
                "text": "возможен ганк: Lina",
                "data": {"heroes": ["Lina"]},
            },
        }
    )
    notice = state.notices.recent()[-1]
    assert (notice.level, notice.source) == ("alert", "gank")
    assert notice.data == {"heroes": ["Lina"]}
    assert notice.at > 0
    assert state.notifications == ["возможен ганк: Lina"]


def test_client_state_accepts_plain_text_notice():
    state = ClientState()
    state.accept_notice({"type": "notify", "text": "старый формат"})
    notice = state.notices.recent()[-1]
    assert (notice.level, notice.source, notice.text) == ("info", "server", "старый формат")


def test_cards_render_known_and_extension_modules():
    cards = {
        card["id"]: card
        for card in build_cards(
            {
                "clock": {"clock": "01:02", "minutes": 1, "seconds": 2},
                "player_colors": {"colors": [{"color": "blue", "x": 1, "width": 2}]},
                "probe_health": {"ok": True, "ticks": 4, "seconds": 12.5},
            }
        )
    }
    assert cards["clock"]["title"] == "Время игры"
    assert {"label": "Время", "value": "01:02"} in cards["clock"]["fields"]
    assert {"label": "Цвета", "value": "blue"} in cards["player_colors"]["fields"]
    assert cards["probe_health"]["title"] == "probe_health"
    assert {"label": "ok", "value": "да"} in cards["probe_health"]["fields"]
    assert {"label": "ticks", "value": "4"} in cards["probe_health"]["fields"]


def test_hero_guess_card_shows_sides_and_unknown_slots():
    card = build_cards(
        {
            "hero_guess": {
                "heroes": [
                    {"hero": "Mirana", "slot": 1, "side": "radiant"},
                    {"hero": "Doom", "slot": 8, "side": "dire"},
                ],
                "unknown": [5, 9],
                "confidence": 0.71,
            }
        }
    )[0]
    assert card["title"] == "Герои на верхней панели"
    assert {"label": "Radiant", "value": "1. Mirana"} in card["fields"]
    assert {"label": "Dire", "value": "8. Doom"} in card["fields"]
    assert {"label": "Не опознаны", "value": "5, 9"} in card["fields"]


def test_view_adds_cards_to_snapshot():
    state = ClientState()
    state.set_value("clock", {"clock": "00:07", "minutes": 0, "seconds": 7})
    state.notify("success", "probe_health", "проверка прошла")
    view = create_view(state.snapshot())
    assert [card["id"] for card in view["cards"]] == ["clock"]
    assert view["notifications"][0]["level"] == "success"
    assert "blue" in view["palette"] and "brown" in view["palette"]


def test_core_rules_build_notices():
    rules = build_rules()
    window = rules["gank_window"]({"open": True, "minute": 7})
    assert window.level == "warning" and "7-я минута" in window.text
    assert rules["gank_window"]({"open": False}) is None
    assert rules["gank"]({"open": True, "heroes": ["Lina"]}).level == "alert"
    assert rules["rune_timer"]({"open": True, "seconds_left": 5.4}).text == "скоро руна: через 5 с"


def test_extension_brings_its_own_notice_rule():
    rules = build_rules(modules.extension_files())
    notice = rules["probe_health"]({"ok": True, "ticks": 3, "seconds": 1.0})
    assert notice is not None
    assert notice.level == "success" and "3 тиков" in notice.text


class FakeTransport:
    def __init__(self) -> None:
        self.values: list[dict] = []

    async def push_value(self, message: dict) -> None:
        self.values.append(message)


def test_engine_sends_structured_notice_once():
    async def scenario():
        transport = FakeTransport()
        on_value = make_on_value(transport, build_rules())
        view = ValueView({"open": True, "minute": 3}, 10.0, 1)
        on_value("s1", "gank_window", view)
        await drain()
        assert [message["kind"] for message in transport.values] == ["value", "notify"]
        notice = transport.values[1]["notice"]
        assert (notice["level"], notice["source"], notice["at"]) == (
            "warning",
            "gank_window",
            10.0,
        )
        on_value("s1", "gank_window", view)
        await drain()
        assert [message["kind"] for message in transport.values] == [
            "value",
            "notify",
            "value",
        ]

    asyncio.run(scenario())


def test_engine_sends_expire_for_stale_value():
    async def scenario():
        transport = FakeTransport()
        make_on_expire(transport)("s1", "clock")
        await drain()
        assert transport.values == [{"kind": "expire", "session_id": "s1", "id": "clock"}]

    asyncio.run(scenario())


async def drain() -> None:
    for _ in range(5):
        await asyncio.sleep(0)
