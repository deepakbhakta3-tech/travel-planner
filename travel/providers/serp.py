"""Live flight and hotel prices from Google Flights and Google Hotels, through SerpApi."""
from datetime import date
from urllib.parse import quote_plus

from .. import config
from ..http import ProviderError, fetch
from ..models import Hotel, Place

STARS = {"Budget": "2,3", "Standard": "3,4", "Luxury": "5"}


def _search(source: str, **params) -> dict:
    data = fetch(source, "https://serpapi.com/search.json", params=params | {"currency": "INR", "gl": "in", "hl": "en"},
                 secret={"api_key": config.get("SERPAPI_KEY")}, ttl_hours=6, timeout=45)
    if data.get("error"):
        raise ProviderError(f"{source}: no results for these dates.")
    return data


def flights(from_codes: list[str], to_codes: list[str], depart: date, ret: date) -> list[dict]:
    """Cheapest round trips for ONE adult. The planner multiplies by travellers, so the meaning of the price is never in doubt."""
    data = _search("Google Flights", engine="google_flights", departure_id=",".join(from_codes), arrival_id=",".join(to_codes),
                   outbound_date=depart.isoformat(), return_date=ret.isoformat(), type=1, adults=1, sort_by=2)
    out = []
    for f in (data.get("best_flights") or []) + (data.get("other_flights") or []):
        legs = f.get("flights") or []
        if not legs or not f.get("price"):
            continue
        out.append({"price": f["price"], "hours": (f.get("total_duration") or sum(leg.get("duration", 0) for leg in legs)) / 60,
                    "airline": " + ".join(dict.fromkeys(leg.get("airline", "") for leg in legs)), "stops": len(legs) - 1,
                    "from": legs[0]["departure_airport"]["id"], "to": legs[-1]["arrival_airport"]["id"],
                    "departs": legs[0]["departure_airport"].get("time", "")})
    return sorted(out, key=lambda x: x["price"])


def hotels(place: Place, tier: str, check_in: date, check_out: date, adults_per_room: int) -> list[Hotel]:
    data = _search("Google Hotels", engine="google_hotels", q=f"hotels in {place.label}", check_in_date=check_in.isoformat(),
                   check_out_date=check_out.isoformat(), adults=adults_per_room, hotel_class=STARS[tier])
    out = []
    for h in data.get("properties") or []:
        rate = (h.get("rate_per_night") or {}).get("extracted_lowest")
        if not rate or not h.get("name"):
            continue
        out.append(Hotel(h["name"], tier, round(rate), True, "Google Hotels", h.get("overall_rating"), h.get("reviews"),
                         h.get("link") or f"https://www.google.com/travel/search?q={quote_plus(h['name'] + ' ' + place.name)}"))
    return sorted(out, key=lambda h: h.room_night)
