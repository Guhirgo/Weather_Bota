from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher, get_close_matches
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Any

API_URL = "https://www.meteo.gov.ua/fmi.json"
STATIONS_URL = "https://www.meteo.gov.ua/ua/_meteo-stations.js?2025-02-11-0"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Referer": "https://www.meteo.gov.ua/",
}

WEEKDAYS_UA = {
    0: "Понеділок",
    1: "Вівторок",
    2: "Середа",
    3: "Четвер",
    4: "П'ятниця",
    5: "Субота",
    6: "Неділя",
}

WEATHER_TRANSLATIONS = {
    "clear": "ясно",
    "mostly clear": "малохмарно",
    "partly cloudy": "мінлива хмарність",
    "mostly cloudy": "хмарно з проясненнями",
    "overcast": "хмарно",
    "light rain": "слабкий дощ",
    "periods of light rain": "часом слабкий дощ",
    "moderate rain": "помірний дощ",
    "rain": "дощ",
    "heavy rain": "сильний дощ",
    "light showers": "слабкий зливовий дощ",
    "showers": "зливовий дощ",
    "heavy showers": "сильний зливовий дощ",
    "drizzle": "мряка",
    "freezing drizzle": "мряка та ожеледь",
    "light snow": "слабкий сніг",
    "moderate snow": "помірний сніг",
    "heavy snow": "сильний сніг",
    "snow": "сніг",
    "light sleet": "слабкий дощ зі снігом",
    "sleet": "дощ зі снігом",
    "freezing rain": "льодяний дощ",
    "fog": "туман",
    "mist": "імла",
    "thunderstorm": "гроза",
    "hail": "град",
}

WEATHER_EMOJI = {
    "ясно": "☀️",
    "малохмарно": "🌤️",
    "мінлива хмарність": "⛅",
    "хмарно з проясненнями": "🌥️",
    "хмарно": "☁️",
    "імла": "🌫️",
    "місцями туман": "🌫️",
    "туман": "🌫️",
    "туман і паморозь": "🌫️",
    "мряка": "🌦️",
    "слабка мряка": "🌦️",
    "помірна мряка": "🌦️",
    "сильна мряка": "🌧️",
    "мряка та ожеледь": "🧊",
    "слабкий дощ": "🌦️",
    "часом слабкий дощ": "🌦️",
    "помірний дощ": "🌧️",
    "дощ": "🌧️",
    "сильний дощ": "🌧️",
    "слабкий зливовий дощ": "🌦️",
    "зливовий дощ": "🌧️",
    "сильний зливовий дощ": "⛈️",
    "слабкий дощ зі снігом": "🌨️",
    "помірний дощ зі снігом": "🌨️",
    "дощ зі снігом": "🌨️",
    "слабкий сніг": "🌨️",
    "помірний сніг": "🌨️",
    "сильний сніг": "❄️",
    "сніг": "❄️",
    "сніжна крупа": "🌨️",
    "льодяний дощ": "🧊",
    "льодяний дощ, ожеледь": "🧊",
    "дощ, ожеледь": "🧊",
    "град": "🧊",
    "слабкий град": "🧊",
    "гроза": "⛈️",
    "дощ невеликий, гроза": "⛈️",
    "дощ помірний, гроза": "⛈️",
    "гроза, дощ": "⛈️",
    "гроза з градом": "⛈️",
    "гроза сильна з дощем": "⛈️",
    "гроза сильна з градом": "⛈️",
    "шквал": "💨",
    "смерч": "🌪️",
    "слабка пилова буря": "🌪️",
    "помірна пилова буря": "🌪️",
    "пилова буря": "🌪️",
    "сильна пилова буря": "🌪️",
    "хуртовина": "🌨️",
    "сильна хуртовина": "🌨️",
    "поземок": "🌨️",
    "сильний поземок": "🌨️",
    "немає даних": "❔",
}


@dataclass
class Station:
    city: str
    region: str
    station_id: int
    lat: float
    lon: float


@dataclass
class DayForecast:
    date: datetime
    min_temp: int | None
    max_temp: int | None
    night_weather: str
    day_weather: str
    precipitation_mm: float
    day_wind: str


def fetch_json(url: str) -> dict[str, Any]:
    request = Request(url, headers=HEADERS)
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def fetch_text(url: str) -> str:
    request = Request(url, headers=HEADERS)
    with urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8")


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    value = value.replace("’", "'").replace("`", "'")
    value = re.sub(r"[^0-9a-zа-яіїєґ'\- ]+", " ", value)
    return " ".join(value.split())


def load_stations() -> list[Station]:
    content = fetch_text(STATIONS_URL)
    oblast_match = re.search(r"const METEO_OBLASTI = (\{.*?\});", content, re.DOTALL)
    stations_match = re.search(r"const METEO_STATIONS = (\{.*\});", content, re.DOTALL)

    if not oblast_match or not stations_match:
        raise ValueError("Не вдалося прочитати список метеостанцій.")

    oblasts = json.loads(oblast_match.group(1))
    stations_raw = json.loads(stations_match.group(1))

    stations: list[Station] = []
    for item in stations_raw.values():
        stations.append(
            Station(
                city=str(item["t"]),
                region=str(oblasts[str(item["o"])]),
                station_id=int(item["i"]),
                lat=float(item["x"]),
                lon=float(item["y"]),
            )
        )
    return stations


def station_index(stations: list[Station]) -> dict[int, Station]:
    return {station.station_id: station for station in stations}


def similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize_text(left), normalize_text(right)).ratio()


def find_stations(query: str, stations: list[Station]) -> list[Station]:
    normalized_query = normalize_text(query)

    exact_matches = [
        station for station in stations if normalize_text(station.city) == normalized_query
    ]
    if exact_matches:
        return _deduplicate(exact_matches)

    partial_matches = [
        station for station in stations if normalized_query in normalize_text(station.city)
    ]
    if partial_matches:
        return _deduplicate(partial_matches)

    city_index: dict[str, list[Station]] = {}
    for station in stations:
        city_index.setdefault(normalize_text(station.city), []).append(station)

    close_city_names = get_close_matches(
        normalized_query,
        city_index.keys(),
        n=6,
        cutoff=0.6,
    )

    fuzzy_matches: list[Station] = []
    for city_name in close_city_names:
        fuzzy_matches.extend(city_index[city_name])

    return _deduplicate(fuzzy_matches)


def try_autocorrect(query: str, matches: list[Station]) -> Station | None:
    if not matches:
        return None

    scored_matches = sorted(
        matches,
        key=lambda station: similarity(query, station.city),
        reverse=True,
    )
    best_match = scored_matches[0]
    best_score = similarity(query, best_match.city)
    second_score = similarity(query, scored_matches[1].city) if len(scored_matches) > 1 else 0.0

    if best_score >= 0.72 and (best_score - second_score >= 0.12 or len(scored_matches) == 1):
        return best_match
    return None


def nearest_station(lat: float, lon: float, stations: list[Station]) -> Station:
    return min(
        stations,
        key=lambda station: haversine_km(lat, lon, station.lat, station.lon),
    )


def fetch_weather(city: str, region: str) -> dict[str, Any]:
    params = urlencode({
        "city": city,
        "region": region,
        "lang": "ua",
        "action": "getCityWeather",
    })
    return fetch_json(f"{API_URL}?{params}")


def build_daily_forecast(data_detailed: list[dict[str, Any]], days_to_show: int) -> list[DayForecast]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in data_detailed:
        grouped.setdefault(item["time"][:8], []).append(item)

    daily_forecasts: list[DayForecast] = []
    for date_key in sorted(grouped.keys())[:days_to_show]:
        items = grouped[date_key]
        date_obj = parse_time(items[0]["time"])

        temps = [item["meantemp"] for item in items if item.get("meantemp") is not None]
        min_temp = min(temps) if temps else None
        max_temp = max(temps) if temps else None

        night_item = pick_item_by_hour(items, 3)
        day_item = pick_item_by_hour(items, 15)
        precipitation_mm = round(sum(float(item.get("meanprecip") or 0) for item in items), 1)

        day_wind_speed = day_item.get("WindSpeedMS") if day_item else None
        day_wind_direction = day_item.get("WindCompass8") if day_item else None
        if day_wind_speed is None or not day_wind_direction:
            day_wind = "немає даних"
        else:
            day_wind = f"{day_wind_direction}, {day_wind_speed} м/с"

        daily_forecasts.append(
            DayForecast(
                date=date_obj,
                min_temp=min_temp,
                max_temp=max_temp,
                night_weather=translate_weather((night_item.get("Weather") or "") if night_item else ""),
                day_weather=translate_weather((day_item.get("Weather") or "") if day_item else ""),
                precipitation_mm=precipitation_mm,
                day_wind=day_wind,
            )
        )

    return daily_forecasts


def forecast_message(city: str, region: str, forecast_days: list[DayForecast]) -> str:
    lines = [f"📍 <b>{city}, {region}</b>"]
    for day in forecast_days[:2]:
        weekday = WEEKDAYS_UA[day.date.weekday()]
        date_label = day.date.strftime("%d.%m.%Y")
        lines.append("")
        lines.append(f"📅 <b>{weekday}, {date_label}</b>")
        lines.append(f"🌡️ {format_temp(day.min_temp)} ... {format_temp(day.max_temp)}")
        lines.append(f"🌙 Вночі: {weather_with_emoji(day.night_weather)}")
        lines.append(f"☀️ Вдень: {weather_with_emoji(day.day_weather)}")
        lines.append(f"💧 Опади: {day.precipitation_mm} мм")
        lines.append(f"💨 Вітер: {day.day_wind}")
    return "\n".join(lines)


def weather_for_station(station: Station, days: int = 2) -> list[DayForecast]:
    data = fetch_weather(station.city, station.region)
    data_detailed = data.get("dataDetailed")
    if not isinstance(data_detailed, list) or not data_detailed:
        raise ValueError("API не повернуло погодинні дані.")
    return build_daily_forecast(data_detailed, days)


def parse_time(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%dT%H%M%S")


def format_temp(value: int | None) -> str:
    if value is None:
        return "немає даних"
    return f"{value:+d}°C"


def translate_weather(value: str) -> str:
    normalized = value.strip().lower()
    if not normalized:
        return "немає даних"
    if normalized in WEATHER_TRANSLATIONS:
        return WEATHER_TRANSLATIONS[normalized]

    if "thunder" in normalized and "hail" in normalized:
        return "гроза з градом"
    if "thunder" in normalized and "rain" in normalized:
        return "гроза, дощ"
    if "thunder" in normalized:
        return "гроза"
    if "tornado" in normalized:
        return "смерч"
    if "squall" in normalized:
        return "шквал"
    if "dust" in normalized and "storm" in normalized:
        return "пилова буря"
    if "blizzard" in normalized:
        return "хуртовина"
    if "freezing" in normalized and "drizzle" in normalized:
        return "мряка та ожеледь"
    if "freezing" in normalized and "rain" in normalized:
        return "льодяний дощ"
    if "hail" in normalized:
        return "град"
    if "graupel" in normalized:
        return "сніжна крупа"
    if "mist" in normalized:
        return "імла"
    if "fog" in normalized:
        return "туман"
    if "drizzle" in normalized:
        if "light" in normalized:
            return "слабка мряка"
        if "heavy" in normalized:
            return "сильна мряка"
        if "moderate" in normalized:
            return "помірна мряка"
        return "мряка"
    if "sleet" in normalized or ("rain" in normalized and "snow" in normalized):
        if "light" in normalized:
            return "слабкий дощ зі снігом"
        if "moderate" in normalized:
            return "помірний дощ зі снігом"
        return "дощ зі снігом"
    if "shower" in normalized:
        if "light" in normalized:
            return "слабкий зливовий дощ"
        if "heavy" in normalized:
            return "сильний зливовий дощ"
        return "зливовий дощ"
    if "snow" in normalized:
        if "light" in normalized:
            return "слабкий сніг"
        if "moderate" in normalized:
            return "помірний сніг"
        if "heavy" in normalized:
            return "сильний сніг"
        return "сніг"
    if "rain" in normalized:
        if "periods of light rain" in normalized:
            return "часом слабкий дощ"
        if "light" in normalized:
            return "слабкий дощ"
        if "moderate" in normalized:
            return "помірний дощ"
        if "heavy" in normalized:
            return "сильний дощ"
        return "дощ"
    if "overcast" in normalized:
        return "хмарно"
    if "mostly cloudy" in normalized:
        return "хмарно з проясненнями"
    if "partly cloudy" in normalized:
        return "мінлива хмарність"
    if "mostly clear" in normalized:
        return "малохмарно"
    if "clear" in normalized or "sunny" in normalized:
        return "ясно"
    return normalized


def weather_emoji(value: str) -> str:
    if value in WEATHER_EMOJI:
        return WEATHER_EMOJI[value]
    normalized = value.lower()
    if "гроза" in normalized:
        return "⛈️"
    if "смерч" in normalized:
        return "🌪️"
    if "шквал" in normalized:
        return "💨"
    if "буря" in normalized:
        return "🌪️"
    if "град" in normalized or "ожеледь" in normalized or "льодяний" in normalized:
        return "🧊"
    if "туман" in normalized or "імла" in normalized:
        return "🌫️"
    if "мряка" in normalized:
        return "🌦️"
    if "зливовий дощ" in normalized or "дощ" in normalized:
        return "🌧️"
    if "сніг" in normalized or "хуртовина" in normalized or "крупа" in normalized or "поземок" in normalized:
        return "🌨️"
    if "хмарно" in normalized:
        return "☁️"
    if "малохмарно" in normalized:
        return "🌤️"
    if "мінлива хмарність" in normalized:
        return "⛅"
    if "ясно" in normalized:
        return "☀️"
    return "🌍"


def weather_with_emoji(value: str) -> str:
    return f"{weather_emoji(value)} {value}"


def pick_item_by_hour(items: list[dict[str, Any]], target_hour: int) -> dict[str, Any] | None:
    candidates = [item for item in items if parse_time(item["time"]).hour == target_hour]
    if candidates:
        return candidates[0]
    return min(
        items,
        key=lambda item: abs(parse_time(item["time"]).hour - target_hour),
        default=None,
    )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(a))


def _deduplicate(stations: list[Station]) -> list[Station]:
    unique: list[Station] = []
    seen: set[tuple[str, str]] = set()
    for station in stations:
        key = (station.city, station.region)
        if key not in seen:
            unique.append(station)
            seen.add(key)
    return unique
