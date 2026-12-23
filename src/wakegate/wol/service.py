import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from wakegate.domain import Host
from wakegate.security.audit import AuditLog
from wakegate.security.limits import Cooldown, SlidingWindow
from wakegate.wol.sender import Sender

log = logging.getLogger(__name__)


class Status(StrEnum):
    SENT = "sent"
    UNKNOWN_HOST = "unknown_host"
    RATE_LIMITED = "rate_limited"
    COOLDOWN = "cooldown"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class WakeResult:
    status: Status
    host: Host | None = None
    retry_after: int = 0


class WakeService:
    def __init__(
        self,
        hosts: Mapping[str, Host],
        sender: Sender,
        cooldown: Cooldown,
        limiter: SlidingWindow,
        audit: AuditLog,
        audit_throttle: Cooldown,
    ) -> None:
        self._hosts = hosts
        self._sender = sender
        self._cooldown = cooldown
        self._limiter = limiter
        self._audit = audit
        self._audit_throttle = audit_throttle

    def wake(self, user_id: int, mac: str) -> WakeResult:
        # Synchronous on purpose: with no await points, limit checks and send are atomic in the event loop.
        result = self._wake(user_id, mac)
        if result.status is Status.RATE_LIMITED:
            # Every other status is bounded by the limiter; this one could flush the journal.
            if self._audit_throttle.remaining(user_id):
                return result
            self._audit_throttle.start(user_id)
        self._audit.record(
            "wake",
            user_id=user_id,
            status=result.status.value,
            host=result.host.name if result.host else "",
            mac=mac,
        )
        return result

    def _wake(self, user_id: int, mac: str) -> WakeResult:
        host = self._hosts.get(mac)
        if wait := self._limiter.acquire(user_id):
            return WakeResult(Status.RATE_LIMITED, host, math.ceil(wait))
        if host is None:
            return WakeResult(Status.UNKNOWN_HOST)
        if wait := self._cooldown.remaining(mac):
            return WakeResult(Status.COOLDOWN, host, math.ceil(wait))
        try:
            self._sender.send(host)
        except OSError as exc:
            log.error("send failed: host=%s error=%s", host.name, exc)
            return WakeResult(Status.FAILED, host)
        self._cooldown.start(mac)
        return WakeResult(Status.SENT, host)
