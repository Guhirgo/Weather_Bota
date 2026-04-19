from __future__ import annotations
from dotenv import load_dotenv
import asyncio
import contextlib
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, User

from keyboards import admin_menu, cancel_menu, main_menu, station_choices
from storage import Database, UserRecord
from weather_service import (
    Station,
    find_stations,
    forecast_message,
    load_stations,
    nearest_station,
    station_index,
    try_autocorrect,
    weather_for_station,
)

from dotenv import load_dotenv

try:
    TIMEZONE = ZoneInfo("Europe/Kyiv")
except Exception as e:
    logging.warning("Timezone Europe/Kyiv not found; please install tzdata (pip install tzdata). Falling back to UTC. Error: %s", e)
    TIMEZONE = ZoneInfo("UTC")

router = Router()


class UserStates(StatesGroup):
    waiting_for_city = State()
    waiting_for_notify_time = State()
    waiting_for_broadcast = State()


@dataclass
class Config:
    bot_token: str
    admin_ids: set[int]
    db_path: str


def load_config() -> Config:
    load_dotenv()  # Цей рядок завантажує дані з файлу .env

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("Потрібно задати змінну середовища BOT_TOKEN.")

    admin_ids_raw = os.getenv("ADMIN_IDS", "")
    admin_ids = {
        int(item.strip())
        for item in admin_ids_raw.split(",")
        if item.strip().isdigit()
    }

    db_path = os.getenv("DB_PATH", "bot_data/weather_bot.sqlite3")
    return Config(bot_token=bot_token, admin_ids=admin_ids, db_path=db_path)

def get_full_name(user: User) -> str:
    parts = [user.first_name, user.last_name or ""]
    return " ".join(part for part in parts if part).strip()


def is_admin(user_id: int, config: Config) -> bool:
    return user_id in config.admin_ids


def validate_time(value: str) -> bool:
    return bool(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value))


async def ensure_user_record(message: Message, db: Database, config: Config) -> UserRecord:
    db.upsert_user(
        telegram_id=message.from_user.id,
        username=message.from_user.username,
        full_name=get_full_name(message.from_user),
        is_admin=is_admin(message.from_user.id, config),
    )
    user = db.get_user(message.from_user.id)
    assert user is not None
    return user


def require_station(user: UserRecord, stations_by_id: dict[int, Station]) -> Station | None:
    if user.station_id is None:
        return None
    return stations_by_id.get(user.station_id)


def profile_text(user: UserRecord) -> str:
    city_line = f"{user.city}, {user.region}" if user.city and user.region else "не вказано"
    geo_line = (
        f"{user.lat:.5f}, {user.lon:.5f}"
        if user.lat is not None and user.lon is not None
        else "немає"
    )
    source_line = user.location_source or "немає"
    notify_line = user.notify_time or "не задано"
    status_line = "увімкнено" if user.notifications_enabled else "вимкнено"
    username_line = f"Username: @{user.username}\n" if user.username else "Username: немає\n"
    return (
        "👤 <b>Твій профіль</b>\n"
        f"ID: <code>{user.telegram_id}</code>\n"
        f"{username_line}"
        f"Ім'я: {user.full_name}\n"
        f"Місце: {city_line}\n"
        f"Геодані: {geo_line}\n"
        f"Джерело місця: {source_line}\n"
        f"Час сповіщення: {notify_line}\n"
        f"Розсилка: {status_line}"
    )


def admin_users_report(users: list[UserRecord]) -> list[str]:
    if not users:
        return ["Користувачів ще немає."]

    chunks: list[str] = []
    current_chunk = ["👥 <b>Користувачі</b>"]
    for index, user in enumerate(users, start=1):
        username = f"@{user.username}" if user.username else "без username"
        location = f"{user.city}, {user.region}" if user.city and user.region else "не вказано"
        geo = (
            f"{user.lat:.5f}, {user.lon:.5f}"
            if user.lat is not None and user.lon is not None
            else "немає"
        )
        current_chunk.append(
            f"\n{index}. <code>{user.telegram_id}</code> {username}\n"
            f"   {user.full_name}\n"
            f"   Місце: {location}\n"
            f"   Гео: {geo}\n"
            f"   Час: {user.notify_time or 'не задано'} | "
            f"Розсилка: {'on' if user.notifications_enabled else 'off'}"
        )
        if len("\n".join(current_chunk)) > 3000:
            chunks.append("\n".join(current_chunk[:-1]))
            current_chunk = ["👥 <b>Користувачі</b>", current_chunk[-1]]
    chunks.append("\n".join(current_chunk))
    return chunks


@router.message(CommandStart())
async def start_handler(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await state.clear()
    text = (
        "👋 Вітаю! Я — твій дружній погодний помічник.\n\n"
        "Я беру дані з meteo.gov.ua і підскажу погоду на сьогодні та завтра, допоможу вибрати місце і надішлю щоденний прогноз у зручний для тебе час.\n\n"
        "Щоб почати: натисни «🏙 Вказати місце» або надішли свою геолокацію. Щоб отримати прогноз — натисни «🌤 Прогноз».\n\n"
        "Спробуй — я поруч, коли потрібна погода!"
    )
    if not user.city:
        text += "\n\nПочати можна, надіславши геолокацію або вказавши місто."
    await message.answer(text, reply_markup=main_menu(user.is_admin))


@router.message(F.text == "Скасувати")
async def cancel_handler(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await state.clear()
    await message.answer("Дію скасовано.", reply_markup=main_menu(user.is_admin))


@router.message(F.text == "👤 Мій профіль")
async def profile_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await message.answer(profile_text(user), reply_markup=main_menu(user.is_admin))


@router.message(F.text == "🏙 Вказати місце")
async def ask_city_handler(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await state.set_state(UserStates.waiting_for_city)
    await message.answer(
        "Напиши назву міста або села. Наприклад: Київ, Львів, Біла Церква.",
        reply_markup=cancel_menu(),
    )


@router.message(UserStates.waiting_for_city, F.text)
async def city_input_handler(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    stations: list[Station],
) -> None:
    user = await ensure_user_record(message, db, config)
    matches = find_stations(message.text, stations)
    if not matches:
        await message.answer("Не знайшов місце. Спробуй іншу назву.")
        return

    corrected = try_autocorrect(message.text, matches)
    if corrected is not None:
        db.update_location(
            telegram_id=message.from_user.id,
            city=corrected.city,
            region=corrected.region,
            station_id=corrected.station_id,
            lat=corrected.lat,
            lon=corrected.lon,
            location_source="city_autocorrect",
        )
        await state.clear()
        forecast = weather_for_station(corrected, days=2)
        await message.answer(
            f"Автовиправлення: <b>{corrected.city}, {corrected.region}</b>\n\n"
            + forecast_message(corrected.city, corrected.region, forecast),
            reply_markup=main_menu(user.is_admin),
        )
        return

    if len(matches) == 1:
        station = matches[0]
        db.update_location(
            telegram_id=message.from_user.id,
            city=station.city,
            region=station.region,
            station_id=station.station_id,
            lat=station.lat,
            lon=station.lon,
            location_source="city",
        )
        await state.clear()
        forecast = weather_for_station(station, days=2)
        await message.answer(
            forecast_message(station.city, station.region, forecast),
            reply_markup=main_menu(user.is_admin),
        )
        return

    await message.answer(
        "Знайшов кілька варіантів. Обери потрібний:",
        reply_markup=station_choices(matches),
    )


@router.callback_query(F.data.startswith("pick_station:"))
async def pick_station_handler(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    config: Config,
    stations_by_id: dict[int, Station],
) -> None:
    user = callback.from_user
    db.upsert_user(
        telegram_id=user.id,
        username=user.username,
        full_name=get_full_name(user),
        is_admin=is_admin(user.id, config),
    )

    station_id = int(callback.data.split(":", 1)[1])
    station = stations_by_id.get(station_id)
    if station is None:
        await callback.answer("Станцію не знайдено.", show_alert=True)
        return

    db.update_location(
        telegram_id=user.id,
        city=station.city,
        region=station.region,
        station_id=station.station_id,
        lat=station.lat,
        lon=station.lon,
        location_source="city_choice",
    )
    await state.clear()

    forecast = weather_for_station(station, days=2)
    current_user = db.get_user(user.id)
    await callback.message.answer(
        forecast_message(station.city, station.region, forecast),
        reply_markup=main_menu(current_user.is_admin if current_user else False),
    )
    await callback.answer()


@router.message(F.location)
async def location_handler(
    message: Message,
    db: Database,
    config: Config,
    stations: list[Station],
) -> None:
    user = await ensure_user_record(message, db, config)
    station = nearest_station(message.location.latitude, message.location.longitude, stations)
    db.update_location(
        telegram_id=message.from_user.id,
        city=station.city,
        region=station.region,
        station_id=station.station_id,
        lat=message.location.latitude,
        lon=message.location.longitude,
        location_source="geolocation",
    )
    forecast = weather_for_station(station, days=2)
    await message.answer(
        "Місце оновлено за геолокацією.\n\n" + forecast_message(station.city, station.region, forecast),
        reply_markup=main_menu(user.is_admin),
    )


@router.message(F.text == "🌤 Прогноз")
async def forecast_handler(
    message: Message,
    db: Database,
    config: Config,
    stations_by_id: dict[int, Station],
) -> None:
    user = await ensure_user_record(message, db, config)
    station = require_station(user, stations_by_id)
    if station is None:
        await message.answer("Спочатку надішли геолокацію або вкажи місце.")
        return
    forecast = weather_for_station(station, days=2)
    await message.answer(
        forecast_message(station.city, station.region, forecast),
        reply_markup=main_menu(user.is_admin),
    )


@router.message(F.text == "⏰ Час сповіщень")
async def ask_time_handler(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await state.set_state(UserStates.waiting_for_notify_time)
    await message.answer(
        "Введи час щоденної розсилки у форматі HH:MM, наприклад 08:30.",
        reply_markup=cancel_menu(),
    )


@router.message(UserStates.waiting_for_notify_time, F.text)
async def save_time_handler(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    value = message.text.strip()
    if not validate_time(value):
        await message.answer("Неправильний формат. Використай HH:MM, наприклад 07:45.")
        return

    db.set_notify_time(message.from_user.id, value)
    db.set_notifications_enabled(message.from_user.id, True)
    await state.clear()
    await message.answer(
        f"Час розсилки збережено: <b>{value}</b>.",
        reply_markup=main_menu(user.is_admin),
    )


@router.message(F.text == "🔔 Увімкнути розсилку")
async def enable_notifications_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    db.set_notifications_enabled(message.from_user.id, True)
    await message.answer("Щоденну розсилку увімкнено.", reply_markup=main_menu(user.is_admin))


@router.message(F.text == "🔕 Вимкнути розсилку")
async def disable_notifications_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    db.set_notifications_enabled(message.from_user.id, False)
    await message.answer("Щоденну розсилку вимкнено.", reply_markup=main_menu(user.is_admin))


@router.message(F.text == "👑 Адмін-панель")
async def admin_panel_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    if not user.is_admin:
        await message.answer("Доступ заборонено.")
        return
    await message.answer("Адмін-панель.", reply_markup=admin_menu())


@router.message(F.text == "⬅️ Назад")
async def admin_back_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await message.answer("Головне меню.", reply_markup=main_menu(user.is_admin))


@router.message(F.text == "👥 Користувачі")
async def admin_users_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    if not user.is_admin:
        await message.answer("Доступ заборонено.")
        return
    for chunk in admin_users_report(db.list_users()):
        await message.answer(chunk, reply_markup=admin_menu())


@router.message(F.text == "📢 Розсилка")
async def admin_broadcast_prompt(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    if not user.is_admin:
        await message.answer("Доступ заборонено.")
        return
    await state.set_state(UserStates.waiting_for_broadcast)
    await message.answer("Надішли текст, який потрібно розіслати всім користувачам.", reply_markup=cancel_menu())


@router.message(UserStates.waiting_for_broadcast, F.text)
async def admin_broadcast_send(
    message: Message,
    state: FSMContext,
    bot: Bot,
    db: Database,
    config: Config,
) -> None:
    user = await ensure_user_record(message, db, config)
    if not user.is_admin:
        await message.answer("Доступ заборонено.")
        return

    sent = 0
    failed = 0
    for telegram_id in db.all_user_ids():
        try:
            await bot.send_message(telegram_id, f"📢 <b>Повідомлення від адміністратора</b>\n\n{message.text}")
            sent += 1
        except TelegramForbiddenError:
            failed += 1
        except TelegramBadRequest:
            failed += 1

    await state.clear()
    await message.answer(
        f"Розсилку завершено.\nУспішно: {sent}\nПомилок: {failed}",
        reply_markup=admin_menu(),
    )


@router.message()
async def fallback_handler(message: Message, db: Database, config: Config) -> None:
    user = await ensure_user_record(message, db, config)
    await message.answer(
        "Використай кнопки меню: прогноз, місце, геолокація, час сповіщень.",
        reply_markup=main_menu(user.is_admin),
    )


async def notification_loop(bot: Bot, db: Database, stations_by_id: dict[int, Station]) -> None:
    while True:
        now = datetime.now(TIMEZONE)
        current_time = now.strftime("%H:%M")
        current_date = now.date().isoformat()

        for user in db.get_due_users(current_time, current_date):
            station = require_station(user, stations_by_id)
            if station is None:
                continue
            try:
                forecast = weather_for_station(station, days=2)
                await bot.send_message(
                    user.telegram_id,
                    "🔔 <b>Щоденний прогноз</b>\n\n" + forecast_message(station.city, station.region, forecast),
                )
                db.mark_notification_sent(user.telegram_id, current_date)
            except TelegramForbiddenError:
                continue
            except Exception:
                logging.exception("Не вдалося надіслати прогноз користувачу %s", user.telegram_id)

        await asyncio.sleep(20)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    load_dotenv()

    config = load_config()
    db = Database(config.db_path)
    stations = load_stations()
    stations_by_id = station_index(stations)

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    # Оновити короткий та повний опис бота — ці тексти показуються на сторінці бота
    try:
        await bot.set_my_short_description("Дружній погодний бот — прогноз та щоденні сповіщення ☀️🌧️")
        await bot.set_my_description(
            "👋 Вітаю! Я — твій погодний помічник. Отримуй прогноз на сьогодні та завтра, "
            "вказуй місце або надсилай геолокацію, підписуйся на щоденні сповіщення в зручний час. "
            "Натисни «Start», щоб почати."
        )
    except Exception:
        logging.exception("Не вдалося оновити опис бота; продовжую без нього.")

    dp = Dispatcher()

    dp["db"] = db
    dp["config"] = config
    dp["stations"] = stations
    dp["stations_by_id"] = stations_by_id
    dp.include_router(router)

    notification_task = asyncio.create_task(notification_loop(bot, db, stations_by_id))
    try:
        await dp.start_polling(bot)
    finally:
        notification_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await notification_task
        db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
