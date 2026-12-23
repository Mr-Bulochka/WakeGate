import math
import re
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, TelegramObject, Update

from wakegate.bot.panel import Panel
from wakegate.security.audit import AuditLog
from wakegate.security.limits import Cooldown
from wakegate.security.totp import DIGITS, Lock, UnlockStatus

PROMPT = "Locked: TOTP code"
_CODE_RE = re.compile(rf"[0-9]{{{DIGITS}}}")


class LockMiddleware(BaseMiddleware):
    """Second gate, behind AccessMiddleware: nothing is routed until the user enters a TOTP code."""

    def __init__(self, lock: Lock, panel: Panel, audit: AuditLog, audit_throttle: Cooldown) -> None:
        self._lock = lock
        self._panel = panel
        self._audit = audit
        self._audit_throttle = audit_throttle

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, Update):
            return None
        source = event.message or event.callback_query
        if source is None or source.from_user is None:
            return None
        user_id = source.from_user.id
        if self._lock.is_open(user_id):
            return await handler(event, data)
        if isinstance(source, Message):
            await self._unlock(source, user_id)
        else:
            await source.answer(PROMPT, show_alert=True)
        return None

    async def _unlock(self, message: Message, user_id: int) -> None:
        code = (message.text or "").strip()
        if not _CODE_RE.fullmatch(code):
            await message.answer(PROMPT)
            return
        result = self._lock.unlock(user_id, code)
        self._record(user_id, result.status)
        with suppress(TelegramAPIError):
            await message.delete()
        match result.status:
            case UnlockStatus.OK:
                await message.answer("Unlocked", reply_markup=self._panel.page())
            case UnlockStatus.WRONG_CODE:
                await message.answer("Wrong code")
            case UnlockStatus.RATE_LIMITED:
                await message.answer(f"Rate limit: {math.ceil(result.retry_after)}s")

    def _record(self, user_id: int, status: UnlockStatus) -> None:
        if status is UnlockStatus.RATE_LIMITED:
            if self._audit_throttle.remaining(user_id):
                return
            self._audit_throttle.start(user_id)
        self._audit.record("unlock", user_id=user_id, status=status.value)
