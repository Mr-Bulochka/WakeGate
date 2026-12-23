import re
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, SendMessage
from aiogram.types import CallbackQuery, Chat, InlineQuery, Message, Update, User

from wakegate.app import build_dispatcher
from wakegate.bot.messages import describe
from wakegate.bot.panel import PAGE_SIZE, Panel
from wakegate.config import Settings
from wakegate.domain import Host
from wakegate.wol.sender import RouterSender
from wakegate.wol.service import Status, WakeResult

ADMIN = 123456789
STRANGER = 1
WAKE = "wake:aabbccddee01"


def user(user_id):
    return User(id=user_id, is_bot=False, first_name="u")


def message(user_id=ADMIN, chat_type="private", text="/start"):
    chat = Chat(id=user_id, type=chat_type)
    return Message(message_id=1, date=datetime.now(UTC), chat=chat, from_user=user(user_id), text=text)


def press(data, user_id=ADMIN, chat_type="private", inline=False):
    source = None if inline else message(user_id, chat_type)
    query = CallbackQuery(id="1", from_user=user(user_id), chat_instance="1", data=data, message=source)
    return Update(update_id=1, callback_query=query)


@pytest.fixture
def sent(monkeypatch):
    packets = []
    monkeypatch.setattr(RouterSender, "send", lambda self, host: packets.append((self._router_ip, host.name)))
    return packets


@pytest.fixture
def feed(raw, audit, sent, monkeypatch):
    api = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", api)
    dispatcher = build_dispatcher(Settings.model_validate(raw), audit)

    async def run(update):
        api.reset_mock()
        await dispatcher.feed_update(Bot("1:test"), update)
        return [call.args[0] for call in api.await_args_list]

    return run


async def test_start_shows_panel(feed, sent):
    (call,) = await feed(Update(update_id=1, message=message()))
    assert isinstance(call, SendMessage)
    assert [row[0].callback_data for row in call.reply_markup.inline_keyboard] == [WAKE, "wake:aabbccddee02"]
    assert call.reply_markup.inline_keyboard[0][0].text == "PC-01 · 192.168.88.11"
    assert sent == []


async def test_wake_goes_to_router(feed, sent):
    (call,) = await feed(press(WAKE))
    assert sent == [("192.168.88.1", "PC-01")]
    assert isinstance(call, AnswerCallbackQuery)
    assert (call.text, call.show_alert) == ("PC-01: sent", False)


async def test_wake_goes_to_tunnel_endpoint(raw, audit, sent, monkeypatch):
    monkeypatch.setattr(Bot, "__call__", AsyncMock())
    raw["router"]["endpoint"] = "10.77.0.1"
    dispatcher = build_dispatcher(Settings.model_validate(raw), audit)
    await dispatcher.feed_update(Bot("1:test"), press(WAKE))
    assert sent == [("10.77.0.1", "PC-01")]


async def test_double_press_sends_once(feed, sent):
    await feed(press(WAKE))
    (call,) = await feed(press(WAKE))
    assert len(sent) == 1
    assert call.text.startswith("PC-01: cooldown")
    assert call.show_alert


async def test_limits_wired_from_config(raw, audit, sent, monkeypatch):
    api = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", api)
    raw["limits"] = {"host_cooldown": 100, "requests": 2, "window": 300}
    dispatcher = build_dispatcher(Settings.model_validate(raw), audit)
    for _ in range(3):
        await dispatcher.feed_update(Bot("1:test"), press(WAKE))
    texts = [call.args[0].text for call in api.await_args_list]
    # Real clock: a slow machine may lose a few seconds between presses.
    assert texts[0] == "PC-01: sent"
    assert re.fullmatch(r"PC-01: cooldown (9\d|100)s", texts[1])
    assert re.fullmatch(r"Rate limit: (2[789]\d|300)s", texts[2])


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (Status.SENT, "h: sent"),
        (Status.COOLDOWN, "h: cooldown 3s"),
        (Status.RATE_LIMITED, "Rate limit: 3s"),
        (Status.FAILED, "h: send failed"),
        (Status.UNKNOWN_HOST, "Unknown host"),
    ],
)
def test_result_text(status, text):
    assert describe(WakeResult(status, Host("h", "", "", 9), 3)) == text


@pytest.mark.parametrize(
    "update",
    [
        Update(update_id=1, message=message(STRANGER)),
        Update(update_id=1, message=message(ADMIN, "group")),
        press(WAKE, STRANGER),
        press(WAKE, ADMIN, "supergroup"),
        press(WAKE, ADMIN, inline=True),
        Update(update_id=1, inline_query=InlineQuery(id="1", from_user=user(ADMIN), query="", offset="")),
    ],
)
async def test_denied_silently_and_audited(feed, sent, audit_entries, update):
    assert await feed(update) == []
    assert sent == []
    assert [entry["event"] for entry in audit_entries()] == ["denied"]


async def test_denied_flood_logged_once(feed, audit_entries):
    for _ in range(50):
        await feed(press(WAKE, STRANGER))
    assert len(audit_entries()) == 1
    assert audit_entries()[0]["chat_type"] == "private"
    await feed(press(WAKE, STRANGER + 1))
    assert [entry["user_id"] for entry in audit_entries()] == [STRANGER, STRANGER + 1]


@pytest.mark.parametrize("data", ["wake:000000000000", "wake:../../etc", "wake:"])
async def test_forged_target_never_sends(feed, sent, data):
    await feed(press(data))
    assert sent == []


@pytest.fixture
def many_hosts(raw):
    raw["hosts"] = [
        {"name": f"h{i}", "ip": f"192.168.88.{i + 10}", "mac": f"020000000{i:03x}"}
        for i in range(PAGE_SIZE + 1)
    ]


async def test_page_edit(many_hosts, feed, sent):
    calls = await feed(press("page:1"))
    assert [type(call) for call in calls] == [AnswerCallbackQuery, EditMessageReplyMarkup]
    assert calls[1].reply_markup.inline_keyboard[0][0].text == f"h{PAGE_SIZE} · 192.168.88.{PAGE_SIZE + 10}"
    assert sent == []


async def test_unchanged_page_is_not_an_error(raw, audit, monkeypatch):
    error = TelegramBadRequest(method=EditMessageReplyMarkup(), message="message is not modified")
    api = AsyncMock(side_effect=[True, error])
    monkeypatch.setattr(Bot, "__call__", api)
    dispatcher = build_dispatcher(Settings.model_validate(raw), audit)
    await dispatcher.feed_update(Bot("1:test"), press("page:0"))
    assert api.await_count == 2


def test_pagination_covers_every_host():
    hosts = [Host(f"h{i}", "10.0.0.1", f"{i:012x}", 9) for i in range(PAGE_SIZE * 2 + 1)]
    panel = Panel(hosts)
    seen = []
    for number in range(3):
        rows = panel.page(number).inline_keyboard
        seen += [row[0].callback_data for row in rows if row[0].callback_data.startswith("wake:")]
    assert seen == [f"wake:{host.mac}" for host in hosts]
    assert panel.page(-1) == panel.page(0)
    assert panel.page(999) == panel.page(2)
    assert [b.text for b in panel.page(1).inline_keyboard[-1]] == ["‹ 1", "3 ›"]
    navigation = [[b.callback_data for b in panel.page(n).inline_keyboard[-1]] for n in range(3)]
    assert navigation == [["page:1"], ["page:0", "page:2"], ["page:1"]]
