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
from wakegate.bot.middleware import AccessMiddleware
from wakegate.bot.panel import Panel
from wakegate.bot.session import DropStaleUpdates
from wakegate.config import Settings
from wakegate.security.audit import AuditLog
from wakegate.security.limits import Cooldown, SlidingWindow
from wakegate.wol.sender import RouterSender
from wakegate.wol.service import WakeService

ALLOWED_UPDATES = ["message", "callback_query"]
CONNECT_RETRY_DELAY = 5.0

log = logging.getLogger(__name__)


def build_dispatcher(settings: Settings, audit: AuditLog) -> Dispatcher:
    registry = settings.registry()
    limits = settings.limits
    service = WakeService(
        hosts=registry,
        sender=RouterSender(settings.router.ip),
        cooldown=Cooldown(limits.host_cooldown),
        limiter=SlidingWindow(limits.requests, limits.window),
        audit=audit,
        audit_throttle=Cooldown(limits.window),
    )
    # FSM runs ahead of the access check and would allocate state for strangers.
    dispatcher = Dispatcher(disable_fsm=True)
    dispatcher.update.outer_middleware(AccessMiddleware(settings.admins, audit))
    dispatcher.include_router(build_router(service, Panel(registry.values()), settings.router.ip))
    return dispatcher


async def run(bot: Bot, settings: Settings, audit_path: Path) -> None:
    async with bot:
        with AuditLog(audit_path) as audit:
            dispatcher = build_dispatcher(settings, audit)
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
