import logging
import sys

import pytest

from wakegate import logs as logs_module
from wakegate.logs import RedactingFormatter
from wakegate.security import audit as audit_module
from wakegate.security.audit import AuditLog
from wakegate.security.limits import Cooldown, SlidingWindow


def test_sliding_window(clock):
    window = SlidingWindow(2, 60, clock)
    assert window.acquire(1) == 0
    clock.now += 10
    assert window.acquire(1) == 0
    assert window.acquire(1) == 50
    assert window.acquire(2) == 0
    clock.now += 50
    assert window.acquire(1) == 0
    assert window.acquire(1) == 10


def test_cooldown(clock):
    cooldown = Cooldown(5, clock=clock)
    assert cooldown.remaining("a") == 0
    cooldown.start("a")
    clock.now += 2
    assert cooldown.remaining("a") == 3
    assert cooldown.remaining("b") == 0
    clock.now += 3
    assert cooldown.remaining("a") == 0


def test_cooldown_capacity_evicts_oldest(clock):
    cooldown = Cooldown(5, capacity=2, clock=clock)
    for key in ("a", "b", "c"):
        cooldown.start(key)
    assert cooldown.remaining("a") == 0
    assert cooldown.remaining("b") == cooldown.remaining("c") == 5
    cooldown.start("b")
    cooldown.start("d")
    assert cooldown.remaining("c") == 0
    assert cooldown.remaining("b") == 5


def test_audit_escapes_newlines(audit, audit_entries):
    audit.record("wake", user_id=1, mac='x\n{"event": "forged"}')
    entries = audit_entries()
    assert len(entries) == 1
    assert entries[0]["event"] == "wake"


@pytest.mark.parametrize("mac", ["a\u2028b\u0085c", "\ud800"])
def test_audit_survives_hostile_unicode(audit, audit_entries, mac):
    audit.record("wake", user_id=1, mac=mac)
    assert [entry["mac"] for entry in audit_entries()] == [mac]


def test_blocked_rotation_loses_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_module, "MAX_BYTES", 200)
    path = tmp_path / "audit.jsonl"
    backup = tmp_path / "audit.jsonl.1"
    backup.write_text("old", "utf-8")

    def blocked(*args):
        raise PermissionError(13, "in use")

    with AuditLog(path) as log:
        with monkeypatch.context() as patch:
            patch.setattr(logs_module.os, "rename", blocked)
            for number in range(10):
                log.record("denied", user_id=number)
        assert len(path.read_text("utf-8").splitlines()) == 10
        assert backup.read_text("utf-8") == "old"
        log.record("denied", user_id=10)
    assert len(path.read_text("utf-8").splitlines()) == 1
    assert len(backup.read_text("utf-8").splitlines()) == 10


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file locking")
def test_rotation_with_open_reader(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_module, "MAX_BYTES", 200)
    path = tmp_path / "audit.jsonl"
    with AuditLog(path) as log:
        log.record("denied", user_id=0)
        with path.open("rb"):
            for number in range(1, 10):
                log.record("denied", user_id=number)
        assert len(path.read_text("utf-8").splitlines()) == 10


def test_audit_write_failure_reaches_main_log(audit, monkeypatch, caplog):
    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(audit._handler, "shouldRollover", full)
    audit.record("wake", user_id=42)
    assert '"user_id": 42' in caplog.text


def test_audit_rotation(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_module, "MAX_BYTES", 200)
    monkeypatch.setattr(audit_module, "BACKUPS", 2)
    with AuditLog(tmp_path / "audit.jsonl") as log:
        for _ in range(20):
            log.record("denied", user_id=1)
    assert len(list(tmp_path.iterdir())) == 3


def test_token_redacted_in_message_and_traceback():
    formatter = RedactingFormatter("%(message)s", ["SECRET"])
    try:
        raise RuntimeError("url/botSECRET/getMe")
    except RuntimeError:
        record = logging.LogRecord("x", logging.ERROR, "", 0, "failed %s", ("SECRET",), sys.exc_info())
    output = formatter.format(record)
    assert "SECRET" not in output
    assert "failed ***" in output
    assert "url/bot***/getMe" in output
