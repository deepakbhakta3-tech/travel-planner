"""Find places by name, and the airports and railway stations near them."""
import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ..http import ProviderError, fetch
from ..models import Place, distance_km

DATA = Path(__file__).resolve().parent.parent / "data"


@lru_cache
def guide() -> list[dict]:
    return json.loads((DATA / "guide.json").read_text(encoding="utf-8"))


@lru_cache
def airports() -> pd.DataFrame:
    return pd.read_csv(DATA / "airports.csv", keep_default_na=False)


@lru_cache
def stations() -> pd.DataFrame:
    return pd.read_csv(DATA / "stations.csv", keep_default_na=False)


def search(name: str) -> list[Place]:
    """Matches from the built-in guide, then Open-Meteo. The user picks, because names repeat (there are several Manalis)."""
    name = name.strip()
    if len(name) < 2:
        return []
    found = [Place(g["name"], g["lat"], g["lon"], g["region"], "India", "IN") for g in guide() if g["name"].lower() == name.lower()]
    try:
        data = fetch("Place search", "https://geocoding-api.open-meteo.com/v1/search",
                     params={"name": name, "count": 10, "language": "en", "format": "json"}, ttl_hours=24 * 30)
        rows = sorted(data.get("results") or [], key=lambda r: (r.get("country_code") != "IN", -(r.get("population") or 0)))
        online = [Place(r["name"], r["latitude"], r["longitude"], r.get("admin1") or "", r.get("country") or "", r.get("country_code") or "") for r in rows]
    except ProviderError:
        # Offline fallback: cities that have an airport
        df = airports()
        rows = df[df.city.str.contains(name, case=False, regex=False)].head(8)
        online = [Place(r.city, r.lat, r.lon, "", "", r.country) for r in rows.itertuples()]
    for p in online:
        if all(distance_km(p, q) > 25 or p.name.lower() != q.name.lower() for q in found):
            found.append(p)
    return found[:8]


def nearby(df: pd.DataFrame, place: Place, max_km: float, count: int) -> list:
    near = df[(df.lat.sub(place.lat).abs() < max_km / 80) & (df.lon.sub(place.lon).abs() < max_km / 30)]
    rows = [(distance_km(place, r), r) for r in near.itertuples()]
    return [r for d, r in sorted(rows, key=lambda x: x[0]) if d <= max_km][:count]


def airports_for(place: Place) -> list:
    """The closest airport, plus the closest large one if that is a different, busier airport."""
    near = nearby(airports(), place, 350, 40)
    # Crossing a border to reach an airport is rarely practical
    near = [a for a in near if not place.country_code or a.country == place.country_code] or near
    if not near:
        return []
    large = next((a for a in near if a.large), None)
    # A large airport barely further than the closest one is the normal choice
    if large and distance_km(place, large) <= distance_km(place, near[0]) + 15:
        return [large]
    return [near[0]] + ([large] if large else [])


def station_for(place: Place, other: Place):
    """The main station that makes the shortest trip from `other`. A road kilometre counts three times a rail one."""
    near = nearby(stations(), place, 350, 8) if place.country_code == other.country_code == "IN" else []
    return min(near, key=lambda s: distance_km(other, s) + 3 * distance_km(place, s), default=None)
