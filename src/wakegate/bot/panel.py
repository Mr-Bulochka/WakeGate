from collections.abc import Iterable

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from wakegate.bot.callbacks import PageCallback, WakeCallback
from wakegate.domain import Host

PAGE_SIZE = 10


class Panel:
    def __init__(self, hosts: Iterable[Host]) -> None:
        buttons = [
            InlineKeyboardButton(
                text=f"{host.name} · {host.ip}", callback_data=WakeCallback(mac=host.mac).pack()
            )
            for host in hosts
        ]
        self._pages = [buttons[i : i + PAGE_SIZE] for i in range(0, len(buttons), PAGE_SIZE)]

    def page(self, number: int = 0) -> InlineKeyboardMarkup:
        last = len(self._pages) - 1
        number = min(max(number, 0), last)
        rows = [[button] for button in self._pages[number]]
        navigation = []
        if number > 0:
            navigation.append(_page_button(f"‹ {number}", number - 1))
        if number < last:
            navigation.append(_page_button(f"{number + 2} ›", number + 1))
        if navigation:
            rows.append(navigation)
        return InlineKeyboardMarkup(inline_keyboard=rows)


def _page_button(text: str, number: int) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=PageCallback(number=number).pack())
