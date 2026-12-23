from contextlib import suppress

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from wakegate.bot.callbacks import PageCallback, WakeCallback
from wakegate.bot.messages import describe
from wakegate.bot.panel import Panel
from wakegate.wol.service import Status, WakeService


def build_router(service: WakeService, panel: Panel, router_ip: str) -> Router:
    router = Router(name="panel")

    @router.message(CommandStart())
    async def show_panel(message: Message) -> None:
        await message.answer(f"WakeGate · {router_ip}", reply_markup=panel.page())

    @router.callback_query(PageCallback.filter())
    async def turn_page(query: CallbackQuery, callback_data: PageCallback) -> None:
        await query.answer()
        if isinstance(query.message, Message):
            # Repeated press: Telegram rejects an edit that changes nothing.
            with suppress(TelegramBadRequest):
                await query.message.edit_reply_markup(reply_markup=panel.page(callback_data.number))

    @router.callback_query(WakeCallback.filter())
    async def wake(query: CallbackQuery, callback_data: WakeCallback) -> None:
        result = service.wake(query.from_user.id, callback_data.mac)
        await query.answer(describe(result), show_alert=result.status is not Status.SENT)

    return router
