import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.exceptions import (
    ClientDecodeError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)

from wakegate.bot.handlers import build_router
from wakegate.bot.lock import LockMiddleware
from wakegate.bot.middleware import AccessMiddleware
from wakegate.bot.panel import Panel
from wakegate.bot.session import DropStaleUpdates
from wakegate.config import Settings
from wakegate.security.audit import AuditLog
from wakegate.security.limits import Cooldown, SlidingWindow
from wakegate.security.totp import Lock, TotpVerifier
from wakegate.wol.sender import RouterSender
from wakegate.wol.service import WakeService

ALLOWED_UPDATES = ["message", "callback_query"]
CONNECT_RETRY_DELAY = 5.0
TOTP_ATTEMPTS = 5
TOTP_WINDOW = 3600

log = logging.getLogger(__name__)


def build_dispatcher(settings: Settings, audit: AuditLog, totp_key: bytes | None = None) -> Dispatcher:
    if settings.totp.enabled and totp_key is None:
        raise ValueError("totp is enabled without a key")
    registry = settings.registry()
    limits = settings.limits
    service = WakeService(
        hosts=registry,
        sender=RouterSender(settings.router.destination),
        cooldown=Cooldown(limits.host_cooldown),
        limiter=SlidingWindow(limits.requests, limits.window),
        audit=audit,
        audit_throttle=Cooldown(limits.window),
    )
    # FSM runs ahead of the access check and would allocate state for strangers.
    dispatcher = Dispatcher(disable_fsm=True)
    dispatcher.update.outer_middleware(AccessMiddleware(settings.admins, audit))
    panel = Panel(registry.values())
    if totp_key is not None:
        lock = Lock(
            TotpVerifier(totp_key),
            session=settings.totp.session_hours * 3600,
            attempts=SlidingWindow(TOTP_ATTEMPTS, TOTP_WINDOW),
        )
        dispatcher.update.outer_middleware(LockMiddleware(lock, panel, audit, Cooldown(TOTP_WINDOW)))
    dispatcher.include_router(build_router(service, panel, settings.router.ip))
    return dispatcher


async def run(bot: Bot, settings: Settings, audit_path: Path, totp_key: bytes | None = None) -> None:
    async with bot:
        with AuditLog(audit_path) as audit:
            dispatcher = build_dispatcher(settings, audit, totp_key)
            bot.session.middleware(DropStaleUpdates())
            await _connect(bot)
            await dispatcher.start_polling(bot, allowed_updates=ALLOWED_UPDATES)


async def _connect(bot: Bot) -> None:
    """Wait for a usable API. aiogram retries getUpdates, but not the initial getMe."""
    while True:
        try:
            await bot.me()
            return
        except (TelegramNetworkError, TelegramServerError, TelegramRetryAfter, ClientDecodeError) as exc:
            # ClientDecodeError: a proxy or an overloaded gateway answered with HTML.
            delay = max(CONNECT_RETRY_DELAY, getattr(exc, "retry_after", 0))
            log.warning("Telegram is unavailable, retry in %ss: %s", delay, exc)
            await asyncio.sleep(delay)
