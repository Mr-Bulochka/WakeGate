import base64
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.methods import AnswerCallbackQuery, DeleteMessage, SendMessage
from aiogram.types import Update

from tests.test_bot import ADMIN, STRANGER, WAKE, message, press
from wakegate.app import build_dispatcher
from wakegate.config import ConfigError, Settings, load_totp_key
from wakegate.security import totp as module
from wakegate.security.limits import SlidingWindow
from wakegate.security.totp import Lock, TotpVerifier, UnlockStatus, decode_secret, generate_secret, totp
from wakegate.wol.sender import RouterSender

KEY = b"12345678901234567890"
SECRET = base64.b32encode(KEY).decode()


@pytest.mark.parametrize(
    ("timestamp", "code"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_rfc6238_vectors(timestamp, code):
    assert totp(KEY, timestamp // 30) == code


def test_verifier_window_and_single_use(clock):
    clock.now = 3000.0
    codes = {offset: totp(KEY, 100 + offset) for offset in range(-2, 3)}
    assert not TotpVerifier(KEY, clock).verify(codes[-2])
    assert not TotpVerifier(KEY, clock).verify(codes[2])
    for offset in (-1, 0, 1):
        assert TotpVerifier(KEY, clock).verify(codes[offset])
    verifier = TotpVerifier(KEY, clock)
    assert verifier.verify(codes[0])
    assert not verifier.verify(codes[0])
    assert not verifier.verify(codes[-1])
    assert verifier.verify(codes[1])


def test_lock_session_and_attempts(clock):
    clock.now = 3000.0
    lock = Lock(TotpVerifier(KEY, clock), 3600, SlidingWindow(3, 7200, clock), clock)
    assert not lock.is_open(1)
    assert lock.unlock(1, "000000").status is UnlockStatus.WRONG_CODE
    assert not lock.is_open(1)
    assert lock.unlock(1, totp(KEY, 100)).status is UnlockStatus.OK
    assert lock.is_open(1)
    assert not lock.is_open(2)
    clock.now += 3599
    assert lock.is_open(1)
    clock.now += 1
    assert not lock.is_open(1)
    lock.unlock(1, "000000")
    # Even the right code is refused once the attempts are spent.
    result = lock.unlock(1, totp(KEY, int(clock.now) // 30))
    assert (result.status, result.retry_after) == (UnlockStatus.RATE_LIMITED, 3600)
    assert not lock.is_open(1)


def test_generated_secret_round_trip():
    secret = generate_secret()
    assert len(decode_secret(secret)) == 20
    assert decode_secret(f" {secret[:4].lower()} {secret[4:]} ") == decode_secret(secret)
    assert generate_secret() != secret


def write_env(path, *lines):
    path.write_text("\n".join(lines), "utf-8")
    path.chmod(0o600)
    return path


def test_load_key(tmp_path, monkeypatch):
    monkeypatch.delenv("WAKEGATE_TOTP_SECRET", raising=False)
    env = write_env(tmp_path / ".env", f"WAKEGATE_TOTP_SECRET={SECRET}")
    loaded = load_totp_key(env, enabled=True)
    assert loaded.key == KEY
    assert SECRET not in repr(loaded)
    assert load_totp_key(tmp_path / "missing", enabled=False) is None


@pytest.mark.parametrize(
    ("line", "enabled", "error"),
    [
        ("", True, "is not set"),
        (f"WAKEGATE_TOTP_SECRET={SECRET}", False, "not enabled"),
        ("WAKEGATE_TOTP_SECRET=not-base32!", True, "Base32"),
        ("WAKEGATE_TOTP_SECRET=ABCDEFGH", True, "128 bits"),
    ],
)
def test_half_configured_totp_refuses_to_start(tmp_path, monkeypatch, line, enabled, error):
    monkeypatch.delenv("WAKEGATE_TOTP_SECRET", raising=False)
    with pytest.raises(ConfigError, match=error) as info:
        load_totp_key(write_env(tmp_path / ".env", line), enabled=enabled)
    assert "not-base32" not in str(info.value)


@pytest.fixture
def step(monkeypatch):
    monkeypatch.setattr(module, "STEP", 10**12)  # freezes the current step at 0
    return 0


@pytest.fixture
def sent(monkeypatch):
    packets = []
    monkeypatch.setattr(RouterSender, "send", lambda self, host: packets.append(host.name))
    return packets


@pytest.fixture
def feed(raw, audit, sent, step, monkeypatch):
    api = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", api)
    raw["totp"] = {"enabled": True}
    dispatcher = build_dispatcher(Settings.model_validate(raw), audit, KEY)

    async def run(update):
        api.reset_mock()
        await dispatcher.feed_update(Bot("1:test"), update)
        return [call.args[0] for call in api.await_args_list]

    return run


def text(value, user_id=ADMIN):
    return Update(update_id=1, message=message(user_id, text=value))


async def test_locked_panel_sends_nothing(feed, sent):
    (call,) = await feed(press(WAKE))
    assert isinstance(call, AnswerCallbackQuery)
    assert call.show_alert
    (call,) = await feed(text("/start"))
    assert call.reply_markup is None
    assert sent == []


async def test_code_opens_panel_and_is_deleted(feed, sent, audit_entries):
    deletion, reply = await feed(text(totp(KEY, 0)))
    assert isinstance(deletion, DeleteMessage)
    assert isinstance(reply, SendMessage)
    assert reply.reply_markup.inline_keyboard[0][0].callback_data == WAKE
    await feed(press(WAKE))
    assert sent == ["PC-01"]
    assert [(e["event"], e["status"]) for e in audit_entries()] == [("unlock", "ok"), ("wake", "sent")]
    assert totp(KEY, 0) not in str([{k: v for k, v in e.items() if k != "ts"} for e in audit_entries()])


async def test_brute_force_is_limited(feed, sent, audit_entries):
    wrong = next(c for c in ("000000", "000001", "000002") if c not in (totp(KEY, 0), totp(KEY, 1)))
    for _ in range(30):
        await feed(text(wrong))
    (_, reply) = await feed(text(totp(KEY, 0)))
    assert reply.text.startswith("Rate limit")
    await feed(press(WAKE))
    assert sent == []
    statuses = [entry["status"] for entry in audit_entries()]
    assert statuses == ["wrong_code"] * 5 + ["rate_limited"]


async def test_stranger_with_valid_code_is_ignored(feed, sent):
    assert await feed(text(totp(KEY, 0), STRANGER)) == []
    await feed(press(WAKE, STRANGER))
    assert sent == []


def test_enabled_without_key_fails_closed(raw, audit):
    raw["totp"] = {"enabled": True}
    with pytest.raises(ValueError, match="totp"):
        build_dispatcher(Settings.model_validate(raw), audit)
