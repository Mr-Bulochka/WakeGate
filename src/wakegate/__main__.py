import argparse
import asyncio
import logging
import sys
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramUnauthorizedError

from wakegate.app import run
from wakegate.config import ConfigError, load_settings, load_token, load_totp_key
from wakegate.config.loader import TOTP_VAR
from wakegate.logs import setup_logging
from wakegate.security.totp import generate_secret, provisioning_uri

log = logging.getLogger("wakegate")


def main() -> None:
    parser = argparse.ArgumentParser(prog="wakegate")
    parser.add_argument("--home", type=Path, default=Path.cwd(), help="config.toml, .env and logs/ location")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="validate the configuration and exit")
    mode.add_argument("--new-totp", action="store_true", help="print a new TOTP secret and exit")
    arguments = parser.parse_args()
    home: Path = arguments.home

    if arguments.new_totp:
        secret = generate_secret()
        print(f"{TOTP_VAR}={secret}\n{provisioning_uri(secret)}")
        return

    try:
        token = load_token(home / ".env").get_secret_value()
        settings = load_settings(home / "config.toml")
        totp = load_totp_key(home / ".env", enabled=settings.totp.enabled)
    except ConfigError as exc:
        sys.exit(f"wakegate: {exc}")

    summary = (
        f"router {settings.router.destination}, hosts {len(settings.hosts)}, "
        f"admins {len(settings.admins)}, totp {'on' if totp else 'off'}"
    )
    if arguments.check:
        print(f"ok: {summary}")
        return

    try:
        setup_logging([token, *(totp.secrets if totp else ())], home / "logs" / "wakegate.log")
    except OSError as exc:
        sys.exit(f"wakegate: logs: {exc.strerror}")
    log.info("starting: %s", summary)
    try:
        asyncio.run(run(Bot(token), settings, home / "logs" / "audit.jsonl", totp.key if totp else None))
    except KeyboardInterrupt:
        pass
    except TelegramUnauthorizedError:
        log.critical("token rejected by Telegram")
        sys.exit(1)
    except Exception:
        # Logged rather than propagated: the interpreter's own traceback bypasses redaction.
        log.critical("fatal", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
