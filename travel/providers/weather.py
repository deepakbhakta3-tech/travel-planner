"""Daily forecast from Open-Meteo, for the part of the trip inside its 15-day window."""
from datetime import date, timedelta

from ..http import fetch
from ..models import Place

SKY = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog"}


def sky(code: int | None) -> str:
    if code is None:
        return ""
    if code in SKY:
        return SKY[code]
    return "Snow" if 71 <= code <= 77 or code in (85, 86) else "Thunderstorm" if code >= 95 else "Rain"


def forecast(place: Place, start: date, end: date) -> dict[str, dict]:
    last = min(end, date.today() + timedelta(days=14))
    if start > last:
        return {}
    d = fetch("Weather forecast (Open-Meteo)", "https://api.open-meteo.com/v1/forecast",
              params={"latitude": place.lat, "longitude": place.lon, "timezone": "auto", "start_date": start.isoformat(), "end_date": last.isoformat(),
                      "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}, ttl_hours=3)["daily"]
    return {day: {"sky": sky(c), "max": hi, "min": lo, "rain": rain} for day, c, hi, lo, rain in
            zip(d["time"], d["weather_code"], d["temperature_2m_max"], d["temperature_2m_min"], d["precipitation_probability_max"])}
