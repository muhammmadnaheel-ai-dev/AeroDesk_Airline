import json
import re
from urllib.parse import urlencode
from urllib.request import urlopen

LOCATION_API = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_API = "https://api.open-meteo.com/v1/forecast"
CURRENT = "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
DAILY = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
CONDITIONS = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog", 51: "Light drizzle", 53: "Drizzle",
    55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
    67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Light showers", 81: "Showers", 82: "Heavy showers",
    85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorms",
    96: "Thunderstorms with hail", 99: "Heavy thunderstorms with hail",
}


def city_from_question(question):
    """Recognize common city weather and forecast questions."""
    text = question.strip().rstrip("?! .")
    term = r"weather|forecast|temperature|humidity|wind speed"
    if re.fullmatch(rf"(?:(?:today|current)\s+)?(?:{term})(?:\s+(?:today|now))?",
                    text, re.IGNORECASE):
        return ""
    after = re.search(rf"\b(?:{term})\b\s+(?:(?:for|in|at|of|today|current|now)\s+)*(.+)$",
                      text, re.IGNORECASE)
    before = re.search(rf"^(.+?)\s+(?:{term})(?:\s+(?:today|now))?$", text, re.IGNORECASE)
    match = before or after
    if not match:
        return None
    city = re.sub(r"\s+(?:today|right now|now|please)$", "", match[1], flags=re.IGNORECASE)
    return city.strip(" ,")


def weather_data(url, **params):
    with urlopen(url + "?" + urlencode(params), timeout=8) as response:
        return json.load(response)


def get_forecast(city):
    if city.casefold() == "peshawaer":
        city = "Peshawar"
    locations = weather_data(LOCATION_API, name=city, count=1, language="en").get("results", [])
    if not locations:
        return None
    location = locations[0]
    forecast = weather_data(
        FORECAST_API, latitude=location["latitude"], longitude=location["longitude"],
        current=CURRENT, daily=DAILY, timezone="auto", forecast_days=3,
    )
    current = forecast["current"]
    daily = forecast["daily"]
    return {
        "location": ", ".join(dict.fromkeys(
            location[field] for field in ("name", "admin1", "country") if location.get(field)
        )),
        "local_time": current["time"],
        "timezone": forecast["timezone"],
        "condition": CONDITIONS.get(current["weather_code"], "Conditions unavailable"),
        "temperature": current["temperature_2m"],
        "feels_like": current["apparent_temperature"],
        "humidity": current["relative_humidity_2m"],
        "wind": current["wind_speed_10m"],
        "days": [
            {
                "date": day, "condition": CONDITIONS.get(code, "Conditions unavailable"),
                "high": high, "low": low, "precipitation": rain,
            }
            for day, code, high, low, rain in zip(
                daily["time"], daily["weather_code"], daily["temperature_2m_max"],
                daily["temperature_2m_min"], daily["precipitation_probability_max"], strict=True,
            )
        ],
    }
