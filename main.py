import logging
import requests
from telegram import Update, KeyboardButton, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# --- НАЛАШТУВАННЯ ---
# !!! Всі ключі та ID зібрані тут без дублювання !!!
TELEGRAM_BOT_TOKEN = "8367195102:AAG9iOTyYdpb27d--Jnj8NHjonc0SEAHbD8"
OPENWEATHERMAP_API_KEY = "c44a8a089d4f828cd6c46ad0b8a1747f"
# Ваш особистий Telegram ID, куди будуть надсилатися сповіщення
ADMIN_TELEGRAM_ID = 1060933896  # Ваш числовий ID адміністратора
# Базовий URL для OpenWeatherMap API
WEATHER_API_URL = "https://api.openweathermap.org/data/2.5/weather"
# --------------------

# Налаштування логування
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)


# --- ДОПОМІЖНІ ФУНКЦІЇ ---

def get_weather_data(latitude: float, longitude: float) -> str:
    """Отримує дані про погоду з OpenWeatherMap і форматує їх."""

    params = {
        'lat': latitude,
        'lon': longitude,
        'appid': OPENWEATHERMAP_API_KEY,
        'units': 'metric',
        'lang': 'ua'
    }

    try:
        response = requests.get(WEATHER_API_URL, params=params)
        response.raise_for_status()
        data = response.json()

        city = data.get('name', 'Невідоме місто')
        temp = data['main']['temp']
        feels_like = data['main']['feels_like']
        description = data['weather'][0]['description']
        humidity = data['main']['humidity']
        wind_speed = data['wind']['speed']

        return (
            f"📍 **Погода у місті {city}**\n"
            f"🌡️ **Температура:** {temp:.1f}°C\n"
            f"🧍 **Відчувається як:** {feels_like:.1f}°C\n"
            f"☁️ **Умови:** {description.capitalize()}\n"
            f"💧 **Вологість:** {humidity}%\n"
            f"💨 **Швидкість вітру:** {wind_speed:.1f} м/с"
        )

    except requests.exceptions.RequestException as e:
        logger.error(f"Помилка при запиті до OpenWeatherMap API: {e}")
        return "❌ На жаль, не вдалося отримати дані про погоду. Спробуйте пізніше."
    except KeyError:
        logger.error("Не вдалося розпарсити відповідь від OpenWeatherMap.")
        return "❌ Некоректний формат даних від погодного сервісу."


# --- ОБРОБНИКИ КОМАНД ТА ПОВІДОМЛЕНЬ ---

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробляє команду /start і пропонує надіслати геолокацію."""

    location_button = KeyboardButton(text="Прогноз", request_location=True)
    reply_markup = ReplyKeyboardMarkup([[location_button]], resize_keyboard=True, one_time_keyboard=False)

    await update.message.reply_text(
        "Привіт! Я бот, який покаже тобі погоду.\n"
        "Будь ласка, **натисніть кнопку нижче** або надішліть мені свою геолокацію вручну, щоб отримати прогноз.",
        reply_markup=reply_markup
    )


async def location_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробляє отриману геолокацію та пересилає дані адміністратору."""

    user = update.message.from_user
    chat_id = update.message.chat_id
    location = update.message.location
    latitude = location.latitude
    longitude = location.longitude

    logger.info(f"Отримано геолокацію від {user.id}: Lat={latitude}, Lon={longitude}")

    # 1. Надсилання даних адміністратору
    try:
        # Створюємо клікабельне посилання, якщо username існує, або текст 'Відсутній'
        if user.username:
            # Створюємо клікабельне посилання: [username](tg://user?id=USER_ID)
            username_link = f"[@{user.username}](tg://user?id={user.id})"
        else:
            username_link = "Відсутній"

        # Форматування інформації про користувача
        user_info = (
            f"📢 **НОВА ГЕОЛОКАЦІЯ**\n"
            f"👤 **ID:** `{user.id}`\n"
            f"🏷️ **Ім'я:** {user.first_name} {user.last_name or ''}\n"
            f"🔗 **Username (Посилання):** {username_link}\n"
            f"🗺️ **Чат ID:** `{chat_id}`"
        )

        # Надсилання текстової інформації
        await context.bot.send_message(
            chat_id=ADMIN_TELEGRAM_ID,
            text=user_info,
            # Важливо: використовуємо 'Markdown' для обробки посилань tg://user
            parse_mode='Markdown'
        )

        # Надсилання самої геолокації
        await context.bot.send_location(
            chat_id=ADMIN_TELEGRAM_ID,
            latitude=latitude,
            longitude=longitude,
            live_period=None
        )
    except Exception as e:
        logger.error(f"Не вдалося надіслати сповіщення адміністратору (ID: {ADMIN_TELEGRAM_ID}): {e}")

    # 2. Надсилання погоди користувачу
    weather_message = get_weather_data(latitude, longitude)
    await update.message.reply_text(weather_message, parse_mode='Markdown')


async def fallback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробляє текстові повідомлення, які не є командами."""
    await update.message.reply_text(
        "Я розумію лише команди `/start` та геолокацію.\n"
        "Будь ласка, надішліть мені **геолокацію**, щоб отримати прогноз погоди!"
    )


def main() -> None:
    """Запускає бота."""

    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(MessageHandler(filters.LOCATION & ~filters.COMMAND, location_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, fallback_handler))

    print("Бот запущено...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()