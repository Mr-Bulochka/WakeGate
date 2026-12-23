import asyncio
import logging
import sys
from contextlib import suppress
from types import SimpleNamespace

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import (
    ClientDecodeError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.methods import DeleteWebhook, GetMe, GetUpdates
from aiogram.types import User

from wakegate import __main__ as cli
from wakegate import app
from wakegate.bot.session import DropStaleUpdates
from wakegate.config import Settings
from wakegate.logs import SafeRotatingFileHandler

TOKEN = "123456:" + "a" * 35


class FakeSession(BaseSession):
    """Replays scripted getMe/getUpdates outcomes; blocks once getUpdates outcomes run out."""

    def __init__(self, updates, me=()):
        super().__init__()
        self.calls = []
        self.exhausted = asyncio.Event()
        self._updates = list(updates)
        self._me = list(me)

    async def make_request(self, bot, method, timeout=None):  # noqa: ASYNC109
        self.calls.append(method)
        if isinstance(method, GetMe):
            outcome = self._me.pop(0) if self._me else User(id=1, is_bot=True, first_name="b", username="b")
        elif isinstance(method, GetUpdates):
            if not self._updates:
                self.exhausted.set()
                await asyncio.Event().wait()
            outcome = self._updates.pop(0)
        else:
            outcome = True
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        pass


def network_error():
    return TelegramNetworkError(method=GetMe(), message="offline")


async def test_queue_dropped_on_start_and_after_failed_poll():
    session = FakeSession([[], [], network_error(), []])
    session.middleware(DropStaleUpdates())
    bot = Bot(TOKEN, session=session)
    for _ in range(4):
        with suppress(TelegramNetworkError):
            await bot(GetUpdates())
    kinds = [type(call) for call in session.calls]
    assert kinds == [DeleteWebhook, GetUpdates, GetUpdates, GetUpdates, DeleteWebhook, GetUpdates]
    assert all(call.drop_pending_updates for call in session.calls if isinstance(call, DeleteWebhook))


async def test_failed_poll_is_reported_to_aiogram():
    session = FakeSession([network_error()])
    session.middleware(DropStaleUpdates())
    with pytest.raises(TelegramNetworkError):
        await Bot(TOKEN, session=session)(GetUpdates())


async def test_connect_backs_off_between_attempts(monkeypatch):
    delays = []

    async def sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(app, "asyncio", SimpleNamespace(sleep=sleep))
    flood = TelegramRetryAfter(method=GetMe(), message="flood", retry_after=7)
    await app._connect(Bot(TOKEN, session=FakeSession([], me=[network_error(), flood])))
    assert delays == [app.CONNECT_RETRY_DELAY, 7]


async def test_run_waits_for_api_then_polls(raw, tmp_path, monkeypatch):
    monkeypatch.setattr(app, "CONNECT_RETRY_DELAY", 0)
    session = FakeSession(
        [],
        me=[
            network_error(),
            TelegramServerError(method=GetMe(), message="Bad Gateway"),
            TelegramRetryAfter(method=GetMe(), message="flood", retry_after=0),
            ClientDecodeError("html", ValueError(), "<html>"),
        ],
    )
    task = asyncio.create_task(
        app.run(Bot(TOKEN, session=session), Settings.model_validate(raw), tmp_path / "audit.jsonl")
    )
    await asyncio.wait_for(session.exhausted.wait(), 5)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert [type(call) for call in session.calls[:7]] == [GetMe] * 5 + [DeleteWebhook, GetUpdates]
    assert session.calls[6].allowed_updates == ["message", "callback_query"]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("WAKEGATE_TOKEN", TOKEN)
    monkeypatch.delenv("WAKEGATE_TOTP_SECRET", raising=False)
    monkeypatch.setattr(sys, "argv", ["wakegate", "--home", str(tmp_path)])
    example = (app.Path(__file__).parent.parent / "config.example.toml").read_text("utf-8")
    (tmp_path / "config.toml").write_text(example, "utf-8")
    yield tmp_path
    for handler in logging.getLogger().handlers[:]:
        if isinstance(handler, SafeRotatingFileHandler):
            logging.getLogger().removeHandler(handler)
            handler.close()


def fail_with(monkeypatch, exc):
    async def run(*args):
        raise exc

    monkeypatch.setattr(cli, "run", run)


def test_crash_is_redacted(home, monkeypatch, capsys):
    fail_with(monkeypatch, RuntimeError(f"url/bot{TOKEN}/getMe"))
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    output = capsys.readouterr().err
    assert exit_info.value.code == 1
    assert "url/bot***/getMe" in output
    assert TOKEN not in output
    log_file = (home / "logs" / "wakegate.log").read_text("utf-8")
    assert "url/bot***/getMe" in log_file
    assert TOKEN not in log_file


def test_rejected_token(home, monkeypatch):
    fail_with(monkeypatch, TelegramUnauthorizedError(method=GetMe(), message="Unauthorized"))
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 1
    assert "token rejected" in (home / "logs" / "wakegate.log").read_text("utf-8")


def test_ctrl_c_exits_cleanly(home, monkeypatch):
    fail_with(monkeypatch, KeyboardInterrupt())
    cli.main()


def test_config_error_exits(home):
    (home / "config.toml").unlink()
    with pytest.raises(SystemExit, match="wakegate: "):
        cli.main()


def test_check_does_not_start(home, monkeypatch, capsys):
    fail_with(monkeypatch, AssertionError("started"))
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--check"])
    cli.main()
    assert capsys.readouterr().out == "ok: router 192.168.88.1, hosts 2, admins 1, totp off\n"
    assert not (home / "logs").exists()
    (home / "config.toml").write_text("admins = []", "utf-8")
    with pytest.raises(SystemExit, match="admins"):
        cli.main()


def test_totp_key_reaches_run_and_is_redacted(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["wakegate", "--new-totp"])
    cli.main()
    line, uri = capsys.readouterr().out.splitlines()
    secret = line.removeprefix("WAKEGATE_TOTP_SECRET=")
    assert f"secret={secret}&" in uri
    monkeypatch.setenv("WAKEGATE_TOTP_SECRET", secret)
    config = home / "config.toml"
    config.write_text(config.read_text("utf-8") + "\n[totp]\nenabled = true\n", "utf-8")
    received = []

    async def run(bot, settings, audit_path, totp_key):
        received.append(totp_key)
        raise RuntimeError(secret)

    monkeypatch.setattr(cli, "run", run)
    monkeypatch.setattr(sys, "argv", ["wakegate", "--home", str(home)])
    with pytest.raises(SystemExit):
        cli.main()
    assert len(received[0]) == 20
    assert secret not in capsys.readouterr().err
