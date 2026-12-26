"""Cost assumptions and the trip budget. Every estimate in the app comes from the numbers in this file."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .models import CATEGORIES, Hotel, TransportOption, TripRequest, rs

# Rough price level against India, for food, stays, local travel and activities
PRICE_LEVEL = {"IN": 1, "NP": 1, "BD": 1, "LK": 1.1, "VN": 1.2, "BT": 1.4, "TH": 1.6, "ID": 1.6, "MY": 1.6, "AE": 3, "SG": 3.5, "JP": 3,
               "GB": 4, "US": 4.5, "FR": 4, "IT": 3.7, "ES": 3.3, "DE": 3.8, "CH": 6, "AU": 4}
OTHER_COUNTRY = 2.5
CHILD_FACTOR = 0.6  # food and activities; transport is charged at the full fare


@dataclass
class Rates:
    """INR. Per-person rates are per day; the user can change all of them in the app."""
    hotel: int          # per room per night
    food: int           # per adult per day
    local: int          # per vehicle (up to 4 people) per day
    activities: int     # per adult per sightseeing day
    misc_percent: int = 7
    fuel_per_km: float = 7.0
    toll_per_km: float = 1.8
    taxi_per_km: float = 18.0


BASE = {"Budget": Rates(1400, 600, 700, 300), "Standard": Rates(3500, 1200, 1600, 700), "Luxury": Rates(9500, 2800, 3800, 1800)}


def rates_for(tier: str, country_code: str) -> Rates:
    b, k = BASE[tier], PRICE_LEVEL.get(country_code or "IN", OTHER_COUNTRY)
    return Rates(*(round(x * k / 10) * 10 for x in (b.hotel, b.food, b.local, b.activities)))


def peak_factor(start: date) -> float:
    """Christmas and New Year stays cost noticeably more."""
    return 1.3 if (start.month, start.day) >= (12, 20) or (start.month, start.day) <= (1, 3) else 1.0


def travel_days(hours: float) -> int:
    """Days lost to one journey: none up to 7 hours, one up to 18 hours, then one more for each further 24."""
    return 0 if hours <= 7 else 1 + max(0, int((hours - 18 + 23.99) // 24))


def sightseeing_days(req: TripRequest, hours: float) -> int:
    return max(0, req.days - 2 * travel_days(hours))


def hotel_nights(req: TripRequest, hours: float) -> int:
    """Nights spent on a journey of more than a day need no hotel."""
    return max(0, req.nights - 2 * max(0, travel_days(hours) - 1))


def budget(req: TripRequest, transport: TransportOption, hotel: Hotel, r: Rates) -> list[dict]:
    eaters = req.adults + CHILD_FACTOR * req.children
    nights, sights = hotel_nights(req, transport.hours), sightseeing_days(req, transport.hours)
    # Someone who drives there uses the same car locally, so only fuel and parking are added
    local = round(r.local * 0.4) if transport.mode == "Car" else r.local
    rows = {
        "Transport": (transport.price, f"{transport.label}, round trip for {req.people}", transport.live),
        "Hotel": (hotel.room_night * req.rooms * nights, f"{req.rooms} room(s) × {nights} night(s) × {rs(hotel.room_night)}", hotel.live),
        "Food": (r.food * eaters * req.days, f"{rs(r.food)} per adult per day × {req.days} day(s)", False),
        "Local transport": (local * req.vehicles * sights, f"{req.vehicles} vehicle(s) × {sights} day(s) × {rs(local)}", False),
        "Activities": (r.activities * eaters * sights, f"{rs(r.activities)} per adult × {sights} sightseeing day(s)", False),
    }
    rows["Miscellaneous"] = (sum(v[0] for v in rows.values()) * r.misc_percent / 100, f"{r.misc_percent}% safety margin", False)
    return [{"category": c, "amount": round(rows[c][0]), "basis": rows[c][1], "live": rows[c][2]} for c in CATEGORIES]


def split(total: int, parts: int) -> list[int]:
    """Whole rupees that always add back up to the total."""
    return [total // parts + (1 if i < total % parts else 0) for i in range(parts)] if parts else []


def daily(req: TripRequest, costs: list[dict], hours: float) -> list[dict]:
    """Spread the budget over the days. The rows add up exactly to the trip total."""
    amount = {c["category"]: c["amount"] for c in costs}
    days = [dict.fromkeys(CATEGORIES, 0) for _ in range(req.days)]
    t = travel_days(hours)

    def put(category, indexes):
        for i, part in zip(indexes, split(amount[category], len(indexes))):
            days[i][category] += part

    put("Transport", [0, req.days - 1])
    first_night = max(0, t - 1)
    put("Hotel", list(range(first_night, first_night + hotel_nights(req, hours))))
    put("Food", list(range(req.days)))
    put("Local transport", list(range(t, req.days - t)))
    put("Activities", list(range(t, req.days - t)))
    put("Miscellaneous", list(range(req.days)))
    return days


def alert(budget: float, amount: float, what: str = "Estimated cost") -> tuple[str, str]:
    """(level, message): 'over', 'close' at 90% or more, or 'ok'."""
    if amount > budget:
        return "over", f"{what} is {rs(amount - budget)} over your {rs(budget)} budget."
    if amount >= 0.9 * budget:
        return "close", f"{what} has reached {amount / budget:.0%} of your budget. {rs(budget - amount)} is left."
    return "ok", f"{what} is within budget, with {rs(budget - amount)} left."
