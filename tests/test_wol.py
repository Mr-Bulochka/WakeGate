import socket

import pytest

from wakegate.domain import Host
from wakegate.security.limits import Cooldown, SlidingWindow
from wakegate.wol.sender import RouterSender
from wakegate.wol.service import Status, WakeService

MAC = "aabbccddee01"
HOST = Host("PC-01", "192.168.88.11", MAC, 9)


class FakeSender:
    def __init__(self):
        self.sent = []
        self.error = None

    def send(self, host):
        if self.error:
            raise self.error
        self.sent.append(host)


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def service(sender, clock, audit):
    return WakeService(
        hosts={MAC: HOST},
        sender=sender,
        cooldown=Cooldown(5, clock=clock),
        limiter=SlidingWindow(3, 60, clock),
        audit=audit,
        audit_throttle=Cooldown(60, clock=clock),
    )


def test_single_datagram_over_udp():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sink:
        sink.bind(("127.0.0.1", 0))
        sink.settimeout(2)
        RouterSender("127.0.0.1").send(Host("x", "", MAC, sink.getsockname()[1]))
        assert sink.recv(1024) == b"\xff" * 6 + bytes.fromhex(MAC) * 16
        sink.settimeout(0.1)
        with pytest.raises(TimeoutError):
            sink.recv(1024)


def test_broadcast_destination_rejected():
    with pytest.raises(OSError):
        RouterSender("255.255.255.255").send(HOST)


def test_sent(service, sender, audit_entries):
    assert service.wake(1, MAC).status is Status.SENT
    assert sender.sent == [HOST]
    entry = audit_entries()[0]
    assert (entry["event"], entry["user_id"], entry["status"], entry["host"]) == ("wake", 1, "sent", "PC-01")
    assert entry["mac"] == MAC


def test_cooldown_is_shared_between_users(service, sender, clock):
    service.wake(1, MAC)
    result = service.wake(2, MAC)
    assert (result.status, result.retry_after) == (Status.COOLDOWN, 5)
    clock.now += 4.5
    assert service.wake(2, MAC).retry_after == 1
    clock.now += 0.5
    assert service.wake(2, MAC).status is Status.SENT
    assert len(sender.sent) == 2


def test_failure_does_not_start_cooldown(service, sender, caplog):
    sender.error = OSError("unreachable")
    assert service.wake(1, MAC).status is Status.FAILED
    assert "unreachable" in caplog.text
    sender.error = None
    assert service.wake(1, MAC).status is Status.SENT


def test_rate_limit_counts_unknown_hosts(service, sender):
    for _ in range(3):
        assert service.wake(1, "000000000000").status is Status.UNKNOWN_HOST
    assert service.wake(1, MAC).status is Status.RATE_LIMITED
    assert sender.sent == []


def test_rate_limited_flood_audited_once_per_window(service, clock, audit_entries):
    def limited():
        return sum(entry["status"] == "rate_limited" for entry in audit_entries())

    for _ in range(50):
        service.wake(1, MAC)
    assert limited() == 1
    clock.now += 60
    for _ in range(50):
        service.wake(1, MAC)
    assert limited() == 2
