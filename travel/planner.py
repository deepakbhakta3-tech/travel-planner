"""gather() talks to the outside world; compose() is pure calculation, so choices can change without new API calls."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import timedelta
from urllib.parse import quote_plus

from . import config, costs, itinerary, transport
from .http import ProviderError
from .models import TIERS, Attraction, Hotel, Road, TransportOption, TripRequest, rs
from .providers import attractions, places, routes, serp, weather


@dataclass
class TripData:
    road: Road | None = None
    from_airports: list = field(default_factory=list)
    to_airports: list = field(default_factory=list)
    from_station: object = None
    to_station: object = None
    fares: list[dict] = field(default_factory=list)
    hotels: list[Hotel] = field(default_factory=list)
    attractions: list[Attraction] = field(default_factory=list)
    weather: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def gather(req: TripRequest) -> TripData:
    d = TripData(from_airports=places.airports_for(req.origin), to_airports=places.airports_for(req.destination),
                 from_station=places.station_for(req.origin, req.destination), to_station=places.station_for(req.destination, req.origin))
    live = bool(config.get("SERPAPI_KEY"))

    def flights():
        a, b = [x.code for x in d.from_airports], [x.code for x in d.to_airports]
        return serp.flights(a, b, req.depart, req.ret) if live and a and b and not set(a) & set(b) else []

    def hotels():
        return serp.hotels(req.destination, req.hotel_tier, req.depart, req.ret, min(2, req.adults)) if live and req.nights else []

    def safe(source, job, empty):
        try:
            return job(), []
        except ProviderError as e:
            return empty, [str(e)]
        except (AttributeError, KeyError, TypeError, IndexError, ValueError):  # the provider changed its reply format
            return empty, [f"{source} data came back in an unexpected format, so it was skipped."]

    def forecast():
        return weather.forecast(req.destination, req.depart, req.ret)

    with ThreadPoolExecutor(5) as pool:
        road = pool.submit(safe, "Route", lambda: routes.road(req.origin, req.destination), (None, []))
        sights = pool.submit(safe, "Attraction", lambda: attractions.find(req.destination, req.interests or ["Culture", "Nature"]), ([], []))
        jobs = [pool.submit(safe, "Flight", flights, []), pool.submit(safe, "Hotel", hotels, []), pool.submit(safe, "Weather", forecast, {})]
        (d.road, n1), e1 = road.result()
        (d.attractions, n2), e2 = sights.result()
        (d.fares, n3), (d.hotels, n4), (d.weather, n5) = (j.result() for j in jobs)
    d.notes = list(dict.fromkeys(n1 + e1 + n2 + e2 + n3 + n4 + n5))
    return d


def typical_hotel(req: TripRequest, tier: str, r: costs.Rates | None = None) -> Hotel:
    rate = (r or costs.rates_for(tier, req.destination.country_code)).hotel
    return Hotel(f"Typical {tier.lower()} stay", tier, round(rate * costs.peak_factor(req.depart)), False, "Estimate",
                 link="https://www.google.com/travel/search?q=" + quote_plus(f"{tier} hotels in {req.destination.label}"))


def transport_options(req: TripRequest, d: TripData, r: costs.Rates) -> list[TransportOption]:
    flights = transport.flight_options(req, d.from_airports, d.to_airports, d.fares, r) if d.from_airports and d.to_airports else []
    return sorted(flights + transport.ground_options(req, d.road, d.from_station, d.to_station, r), key=lambda o: o.price)


def best_hotel(hotels: list[Hotel]) -> Hotel:
    """Best rated in the cheaper half of the list."""
    ranked = sorted(hotels, key=lambda h: h.room_night)
    return max(ranked[: (len(ranked) + 1) // 2], key=lambda h: (h.rating or 0, -h.room_night))


def alternatives(req: TripRequest, options: list[TransportOption], t: TransportOption, h: Hotel, r: costs.Rates) -> list[dict]:
    """Cheaper versions of the same trip. Each one is fully re-costed, not guessed."""
    base = sum(c["amount"] for c in costs.budget(req, t, h, r))
    cheap_t = min(options, key=lambda o: o.price)
    lower = TIERS[TIERS.index(h.tier) - 1] if h.tier != "Budget" else None
    cheap_h = typical_hotel(req, lower) if lower else h
    lean = replace(r, activities=round(r.activities * 0.3), food=round(r.food * 0.8))
    ideas = []

    def add(title, how, rq, tr, ho, ra):
        if not costs.sightseeing_days(rq, tr.hours) and costs.sightseeing_days(req, t.hours):
            return  # cheaper, but with no holiday left in it
        total = sum(c["amount"] for c in costs.budget(rq, tr, ho, ra))
        if total < base:
            ideas.append({"title": title, "how": how, "total": total, "saving": base - total, "fits": total <= req.budget})

    add(f"Travel by {cheap_t.mode.lower()}", f"{cheap_t.label}, about {cheap_t.hours:.0f} hours each way instead of {t.hours:.0f}", req, cheap_t, h, r)
    if lower:
        add(f"Choose a {lower.lower()} stay", f"About {rs(cheap_h.room_night)} a room per night instead of {rs(h.room_night)}", req, t, cheap_h, r)
    if req.nights >= 2:
        add("Go for one night less", "Same plan, back a day earlier", replace(req, ret=req.ret - timedelta(days=1)), t, h, r)
    add("Pick mostly free sights and simple meals", "Spend 70% less on activities and 20% less on food", req, t, h, lean)
    add("All of the above" if req.nights >= 2 else "Combine these savings", "The lowest-cost version of this trip",
        replace(req, ret=req.ret - timedelta(days=1)) if req.nights >= 2 else req, cheap_t, cheap_h, lean)
    return sorted(ideas, key=lambda x: x["saving"])


def compose(req: TripRequest, d: TripData, r: costs.Rates, choice: TransportOption | None = None, hotel: Hotel | None = None) -> dict:
    """The finished plan as plain data, ready to show, save as JSON or export."""
    options = transport_options(req, d, r)
    if not options:
        raise ProviderError("No way to travel between these places was found. Check the starting point and destination.")
    h = hotel or (best_hotel(d.hotels) if d.hotels else typical_hotel(req, req.hotel_tier, r))
    t = choice or transport.best(options, req, lambda o: sum(c["amount"] for c in costs.budget(req, o, h, r)))
    rows = costs.budget(req, t, h, r)
    total = sum(c["amount"] for c in rows)
    days = itinerary.build(req, d.attractions, t)
    for day, spend in zip(days, costs.daily(req, rows, t.hours)):
        day["costs"], day["total"], day["weather"] = spend, sum(spend.values()), d.weather.get(day["date"])
    warnings = []
    if not costs.sightseeing_days(req, t.hours):
        warnings.append(f"{t.label} takes about {t.hours:.0f} hours each way, which leaves no time for sightseeing. Add days or choose faster transport.")
    if not d.attractions:
        warnings.append("No attraction list could be loaded for this destination, so the days are left open. Each day links to Google Maps ideas.")
    if not any(o.mode in req.modes for o in options):
        warnings.append("Your preferred transport is not available for this route, so the best other option is used.")
    level, message = costs.alert(req.budget, total)
    return {"request": req.to_dict(), "transport": asdict(t), "hotel": asdict(h), "options": [asdict(o) for o in options], "costs": rows, "total": total,
            "per_person": round(total / req.people), "remaining": req.budget - total, "alert": {"level": level, "message": message},
            "days": days, "alternatives": alternatives(req, options, t, h, r), "warnings": warnings}


def checklist(plan: dict) -> list[tuple[str, str]]:
    r, mode = plan["request"], plan["transport"]["mode"]
    code = r["destination"]["country_code"]
    abroad = bool(code) and code != r["origin"]["country_code"]
    cold = any(d["weather"] and (d["weather"]["min"] or 99) < 10 for d in plan["days"]) or "Mountains" in r["interests"]
    book = {"Flight": "Book flights", "Train": "Book train tickets on IRCTC", "Bus": "Book bus tickets", "Car": "Service the car and check tyres"}
    items = [("Bookings", book[mode]), ("Bookings", "Book hotel"), ("Bookings", "Arrange local transport")]
    items += [("Bookings", f"Check permit or booking: {s['what']}") for d in plan["days"] for s in d["stops"] if "Permit" in s["note"] or "Book ahead" in s["note"]]
    items += [("Documents", "Photo ID for every traveller"), ("Documents", "Copies of tickets and hotel bookings")]
    if abroad:
        items += [("Documents", x) for x in ("Passports valid for 6 months or more", "Visa or entry permit", "Travel insurance", "Forex card or local cash")]
    if mode == "Car":
        items += [("Documents", "Driving licence, RC, insurance and PUC"), ("Documents", "FASTag balance")]
    items += [("Packing", x) for x in ("Medicines and first-aid kit", "Chargers and power bank", "Comfortable walking shoes", "Water bottle")]
    if cold:
        items.append(("Packing", "Warm jacket, gloves and cap"))
    if "Beaches" in r["interests"]:
        items.append(("Packing", "Swimwear, sunscreen and towel"))
    if r["children"]:
        items.append(("Packing", "Snacks, games and medicines for children"))
    items += [("Before you leave", x) for x in ("Tell family your plan", "Download offline maps", "Switch off gas, water and lights")]
    return items
