"""Real process, real HTTP and UDP: a local Bot API stand-in and a UDP sink in place of the router."""

import asyncio
import ipaddress
import json
import os
import socket
import subprocess
import sys
import time

import pytest
from aiogram.types import BotFullInfo
from aiohttp import web

TOKEN = "123456:" + "a" * 35
ADMIN = 123456789
STRANGER = 1
HOST_COUNT = 30
BOT_FLAGS = [name for name, field in BotFullInfo.model_fields.items() if field.annotation is bool]

LAUNCHER = """
import sys
from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from wakegate import __main__ as cli

api = TelegramAPIServer.from_base(sys.argv.pop(1))
cli.Bot = lambda token: Bot(token, session=AiohttpSession(api=api))
cli.main()
"""


def mac(number):
    return f"0200000000{number:02x}"


def lan_ip():
    # connect() on UDP only selects a source address; nothing is transmitted.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("10.255.255.254", 9))
        except OSError:
            return None
        ip = ipaddress.IPv4Address(sock.getsockname()[0])
    return ip if ip.is_private and not ip.is_loopback and not ip.is_link_local else None


class FakeTelegram:
    def __init__(self):
        self.calls = []
        self.broken_replies = 1
        self._queue = []
        self._next_id = 1
        self._runner = None
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]

    async def start(self):
        application = web.Application()
        application.router.add_post("/bot{token}/{method}", self._handle)
        self._runner = web.AppRunner(application, shutdown_timeout=0.1, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", self.port).start()

    async def stop(self):
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    def push(self, **content):
        self._queue.append({"update_id": self._next_id, **content})
        self._next_id += 1

    def message(self, user_id, text="/start"):
        self.push(message=self._message(user_id, text))

    def press(self, data, user_id=ADMIN):
        user = {"id": user_id, "is_bot": False, "first_name": "u"}
        query = {"id": str(self._next_id), "from": user, "chat_instance": "1", "data": data}
        self.push(callback_query=query | {"message": self._message(user_id, "panel")})

    def of(self, method):
        return [params for name, params in self.calls if name == method]

    @staticmethod
    def _message(user_id, text):
        user = {"id": user_id, "is_bot": False, "first_name": "u"}
        chat = {"id": user_id, "type": "private"}
        return {"message_id": 1, "date": int(time.time()), "chat": chat, "from": user, "text": text}

    async def _handle(self, request):
        method = request.match_info["method"].lower()
        params = dict(await request.post())
        if request.match_info["token"] != TOKEN:
            return web.json_response(
                {"ok": False, "error_code": 401, "description": "Unauthorized"}, status=401
            )
        if self.broken_replies:
            self.broken_replies -= 1
            return web.Response(status=502, text="<html>Bad Gateway</html>", content_type="text/html")
        self.calls.append((method, params))
        result = True
        if method == "getme":
            result = {"id": 1, "is_bot": True, "first_name": "b", "username": "b"} | dict.fromkeys(
                BOT_FLAGS, False
            )
        elif method == "sendmessage":
            result = self._message(ADMIN, "panel")
        elif method == "deletewebhook" and params.get("drop_pending_updates") == "true":
            self._queue.clear()
        elif method == "getupdates":
            result = await self._poll(params)
        return web.json_response({"ok": True, "result": result})

    async def _poll(self, params):
        offset = int(params.get("offset", 0))
        deadline = time.monotonic() + int(params.get("timeout", 0))
        self._queue = [update for update in self._queue if update["update_id"] >= offset]
        while not self._queue and time.monotonic() < deadline:  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        return self._queue[:100]


async def until(condition, timeout=30):  # noqa: ASYNC109
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def test_full_lifecycle(tmp_path):
    ip = lan_ip()
    if ip is None:
        pytest.skip("no private IPv4 address")

    sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sink.bind((str(ip), 0))
    sink.setblocking(False)
    packets = []

    def received():
        while True:
            try:
                packets.append(sink.recvfrom(2048)[0])
            except BlockingIOError:
                return len(packets)

    network = ipaddress.ip_network(f"{ip}/24", strict=False)
    addresses = [address for address in network.hosts() if address != ip][:HOST_COUNT]
    config = [
        f"admins = [{ADMIN}]",
        f'[router]\naddress = "{ip}/24"\nport = {sink.getsockname()[1]}',
        "[limits]\nrequests = 1000\nhost_cooldown = 3600",
        *(f'[[hosts]]\nname = "ПК-{i}"\nip = "{a}"\nmac = "{mac(i)}"' for i, a in enumerate(addresses)),
    ]
    (tmp_path / "config.toml").write_text("\n".join(config), "utf-8")
    (tmp_path / ".env").write_text(f"WAKEGATE_TOKEN={TOKEN}\n", "utf-8")
    (tmp_path / ".env").chmod(0o600)

    telegram = FakeTelegram()
    environment = {key: value for key, value in os.environ.items() if key != "WAKEGATE_TOKEN"}
    log_path = tmp_path / "stderr.log"
    with log_path.open("wb") as stderr:
        process = subprocess.Popen(  # noqa: ASYNC220, S603
            [sys.executable, "-c", LAUNCHER, f"http://127.0.0.1:{telegram.port}", "--home", str(tmp_path)],
            env=environment,
            stderr=stderr,
        )
    try:
        # Started before the network, then met by a 502: waits, then discards what was queued meanwhile.
        await until(lambda: b"unavailable" in log_path.read_bytes())
        telegram.press(f"wake:{mac(0)}")
        await telegram.start()
        await until(lambda: telegram.of("getupdates"))

        telegram.message(ADMIN)
        await until(lambda: telegram.of("sendmessage"))
        keyboard = json.loads(telegram.of("sendmessage")[0]["reply_markup"])["inline_keyboard"]
        assert keyboard[0][0]["callback_data"] == f"wake:{mac(0)}"
        telegram.press("page:1")
        await until(lambda: telegram.of("editmessagereplymarkup"))
        assert received() == 0

        # A stranger gets neither a reply nor a packet; the double press yields one packet.
        replies = len(telegram.calls)
        telegram.message(STRANGER)
        telegram.press(f"wake:{mac(1)}", STRANGER)
        telegram.press(f"wake:{mac(2)}")
        telegram.press(f"wake:{mac(2)}")
        await until(lambda: len(telegram.of("answercallbackquery")) == 3)
        assert received() == 1
        assert packets[0] == b"\xff" * 6 + bytes.fromhex(mac(2)) * 16
        assert not [p for name, p in telegram.calls[replies:] if name == "sendmessage"]

        # Outage while running: the press made during it is dropped, the next one works.
        await telegram.stop()
        await until(lambda: b"Failed to fetch updates" in log_path.read_bytes())
        telegram.press(f"wake:{mac(3)}")
        polls = len(telegram.of("getupdates"))
        await telegram.start()
        await until(lambda: len(telegram.of("getupdates")) > polls)
        telegram.press(f"wake:{mac(4)}")
        # The packet leaves before the reply, so wait for the reply to get a stable counter.
        await until(lambda: len(telegram.of("answercallbackquery")) == 4)
        assert received() == 2
        assert packets[1][6:12] == bytes.fromhex(mac(4))

        # Burst: every remaining host pressed ten times, exactly one packet each.
        answered = len(telegram.of("answercallbackquery"))
        for _ in range(10):
            for number in range(5, HOST_COUNT):
                telegram.press(f"wake:{mac(number)}")
        await until(lambda: len(telegram.of("answercallbackquery")) == answered + 10 * (HOST_COUNT - 5))
        await asyncio.sleep(0.2)
        assert received() == 2 + HOST_COUNT - 5
        assert {p[6:12].hex() for p in packets[2:]} == {mac(number) for number in range(5, HOST_COUNT)}
        assert process.poll() is None
    finally:
        process.kill()
        process.wait()
        sink.close()
        await telegram.stop()

    assert TOKEN not in log_path.read_text("utf-8", errors="replace")
    lines = (tmp_path / "logs" / "audit.jsonl").read_text("utf-8").splitlines()
    entries = [json.loads(line) for line in lines]
    assert sum(entry.get("status") == "sent" for entry in entries) == len(packets)
    assert [entry["user_id"] for entry in entries if entry["event"] == "denied"] == [STRANGER]
