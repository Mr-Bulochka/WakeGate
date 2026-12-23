from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import TelegramObject, Update

from wakegate.security.audit import AuditLog
from wakegate.security.limits import Cooldown

DENIED_LOG_INTERVAL = 600


class AccessMiddleware(BaseMiddleware):
    """Default-deny gate ahead of all routing: allowlisted users in private chats only."""

    def __init__(self, admins: frozenset[int], audit: AuditLog) -> None:
        self._admins = admins
        self._audit = audit
        # One record per user per interval, so a stranger cannot flush the journal by flooding.
        self._denied = Cooldown(DENIED_LOG_INTERVAL)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user_id, chat_type = _origin(event)
        if user_id in self._admins and chat_type == ChatType.PRIVATE:
            return await handler(event, data)
        key = user_id or 0
        if not self._denied.remaining(key):
            self._denied.start(key)
            self._audit.record("denied", user_id=user_id, chat_type=chat_type or "")
        return None


def _origin(event: TelegramObject) -> tuple[int | None, str | None]:
    if isinstance(event, Update):
        if event.message:
            user = event.message.from_user
            return (user.id if user else None), event.message.chat.type
        if event.callback_query:
            message = event.callback_query.message
            return event.callback_query.from_user.id, (message.chat.type if message else None)
    return None, None
