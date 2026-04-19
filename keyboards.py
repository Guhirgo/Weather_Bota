from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from weather_service import Station


def main_menu(is_admin: bool) -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="🌤 Прогноз"), KeyboardButton(text="🏙 Вказати місце")],
        [KeyboardButton(text="📍 Надіслати геолокацію", request_location=True)],
        [KeyboardButton(text="⏰ Час сповіщень"), KeyboardButton(text="👤 Мій профіль")],
        [KeyboardButton(text="🔔 Увімкнути розсилку"), KeyboardButton(text="🔕 Вимкнути розсилку")],
    ]
    if is_admin:
        keyboard.append([KeyboardButton(text="👑 Адмін-панель")])
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def admin_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="👥 Користувачі"), KeyboardButton(text="📢 Розсилка")],
            [KeyboardButton(text="⬅️ Назад")],
        ],
        resize_keyboard=True,
    )


def cancel_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Скасувати")]],
        resize_keyboard=True,
    )


def station_choices(matches: list[Station]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{station.city}, {station.region}",
                    callback_data=f"pick_station:{station.station_id}",
                )
            ]
            for station in matches[:8]
        ]
    )
