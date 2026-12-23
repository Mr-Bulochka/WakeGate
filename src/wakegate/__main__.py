import argparse
import asyncio
import logging
import sys
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramUnauthorizedError

from wakegate.app import run
from wakegate.config import ConfigError, load_settings, load_token
from wakegate.logs import setup_logging

log = logging.getLogger("wakegate")


def main() -> None:
    parser = argparse.ArgumentParser(prog="wakegate")
    parser.add_argument("--home", type=Path, default=Path.cwd(), help="config.toml, .env and logs/ location")
    home: Path = parser.parse_args().home

    try:
        token = load_token(home / ".env").get_secret_value()
        settings = load_settings(home / "config.toml")
    except ConfigError as exc:
        sys.exit(f"wakegate: {exc}")

    setup_logging(secrets=[token])
    try:
        asyncio.run(run(Bot(token), settings, home / "logs" / "audit.jsonl"))
    except KeyboardInterrupt:
        pass
    except TelegramUnauthorizedError:
        sys.exit("wakegate: token rejected by Telegram")
    except Exception:
        # Logged rather than propagated: the interpreter's own traceback bypasses redaction.
        log.critical("fatal", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
