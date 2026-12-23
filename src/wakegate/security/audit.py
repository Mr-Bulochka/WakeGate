import json
import logging
import os
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType
from typing import Self

MAX_BYTES = 1_000_000
BACKUPS = 5

log = logging.getLogger(__name__)


class _RotatingHandler(RotatingFileHandler):
    def doRollover(self) -> None:
        # On Windows an open reader blocks renaming. Probe first: the stock implementation shifts
        # the backups before it fails, losing one of them on every attempt.
        if self.stream:
            self.stream.close()
            self.stream = None
        probe = f"{self.baseFilename}.rotating"
        try:
            os.rename(self.baseFilename, probe)
        except PermissionError:
            return
        os.rename(probe, self.baseFilename)
        super().doRollover()

    def handleError(self, record: logging.LogRecord) -> None:
        log.error("audit write failed: %s", record.getMessage(), exc_info=True)


class AuditLog:
    """Append-only JSON Lines journal of security-relevant events, size-bounded by rotation."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._handler = _RotatingHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        self._handler.setFormatter(logging.Formatter("%(message)s"))

    def record(self, event: str, *, user_id: int | None, **fields: str | int) -> None:
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "event": event,
            "user_id": user_id,
            **fields,
        }
        # ASCII output: neither Unicode line separators nor lone surrogates can break a record.
        line = json.dumps(entry)
        self._handler.handle(logging.LogRecord("audit", logging.INFO, "", 0, line, None, None))

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._handler.close()
