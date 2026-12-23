from aiogram.filters.callback_data import CallbackData


class WakeCallback(CallbackData, prefix="wake"):
    # MAC, not index: buttons in old messages keep their target after config edits.
    mac: str


class PageCallback(CallbackData, prefix="page"):
    number: int
