from typing import Any

from aiogram import Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware, NextRequestMiddlewareType
from aiogram.methods import DeleteWebhook, GetUpdates, TelegramMethod


class DropStaleUpdates(BaseRequestMiddleware):
    """Discard the update queue before the first poll and after every failed one.

    Callback queries carry no press time, so presses made during an outage cannot be filtered later.
    """

    def __init__(self) -> None:
        self._stale = True

    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[Any],
        bot: Bot,
        method: TelegramMethod[Any],
    ) -> Any:
        if not isinstance(method, GetUpdates):
            return await make_request(bot, method)
        if self._stale:
            await make_request(bot, DeleteWebhook(drop_pending_updates=True))
            self._stale = False
        try:
            return await make_request(bot, method)
        except Exception:
            self._stale = True
            raise
