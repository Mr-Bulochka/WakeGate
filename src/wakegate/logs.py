import logging
import os
from collections.abc import Iterable
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
MAX_BYTES = 1_000_000
BACKUPS = 3


class SafeRotatingFileHandler(RotatingFileHandler):
    def doRollover(self) -> None:
        # On Windows an open reader blocks renaming. Probe first: the stock implementation shifts
        # the backups before it fails, losing one of them on every attempt.
        if self.stream:
            self.stream.close()
            self.stream = None
        try:
            os.rename(self.baseFilename, self.baseFilename)
        except PermissionError:
            return
        super().doRollover()


class RedactingFormatter(logging.Formatter):
    """Masks secrets in the final output, tracebacks included."""

    def __init__(self, fmt: str, secrets: Iterable[str]) -> None:
        super().__init__(fmt)
        self._secrets = tuple(filter(None, secrets))

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text


def setup_logging(secrets: Iterable[str], path: Path) -> None:
    """Log to stderr and to a file: a scheduled task or a service has no visible console."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        logging.StreamHandler(),
        SafeRotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8"),
    ]
    formatter = RedactingFormatter(FORMAT, secrets)
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
