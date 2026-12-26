"""Build and compare door-to-door travel options."""
from collections.abc import Callable
from urllib.parse import quote_plus

from .costs import Rates, sightseeing_days, travel_days
from .models import Place, Road, TransportOption, TripRequest, distance_km

CLASSES = {  # (name, INR per km, minimum fare) for one person, one way
    "Train": {"Budget": ("Sleeper", 0.55, 200), "Standard": ("3AC", 1.45, 550), "Luxury": ("2AC", 2.1, 800)},
    "Bus": {"Budget": ("Non-AC bus", 1.2, 150), "Standard": ("AC seater or sleeper", 2.0, 300), "Luxury": ("Volvo sleeper", 2.8, 500)},
}
HOUR_VALUE = {"Budget": 60, "Standard": 150, "Luxury": 400}  # what an hour saved is worth per person
DAY_VALUE = {"Budget": 800, "Standard": 2000, "Luxury": 6000}  # what a sightseeing day is worth per person


def access(place: Place, hub, req: TripRequest, r: Rates) -> tuple[float, float]:
    """(one-way cost for the group, hours) by taxi between a place and its airport or station."""
    km = max(3, distance_km(place, hub) * 1.35)
    return km * r.taxi_per_km * req.vehicles, km / (28 if km < 40 else 42)


def flight_estimate(km: float, small_airport: bool) -> float:
    """One-way economy fare per person. Small airports have few flights, so fares run higher."""
    return (2300 + 3.6 * min(km, 2500) + 3.0 * max(0, km - 2500)) * (1.4 if small_airport else 1)


def flight_options(req: TripRequest, from_airports: list, to_airports: list, fares: list[dict], r: Rates) -> list[TransportOption]:
    out, origin = [], {a.code: a for a in from_airports}
    a = from_airports[0] if from_airports else None
    for b in to_airports:
        live = [f for f in fares if f["to"] == b.code]
        if live:
            f = live[0]
            start, fare, air = origin.get(f["from"], a), f["price"], f["hours"]
            stops = "non-stop" if not f["stops"] else f"{f['stops']} stop(s)"
            detail = f"{f['airline']}, {stops}, departs {f['departs']}"
        else:
            km = distance_km(a, b)
            if km < 150:
                continue
            start, fare, air = a, 2 * flight_estimate(km, not (a.large and b.large)), km / 750 + 0.6
            detail = "Typical economy fare. Check that flights run on your dates."
        c1, h1 = access(req.origin, start, req, r)
        c2, h2 = access(req.destination, b, req, r)
        out.append(TransportOption(
            "Flight", f"Flight {start.code} to {b.code}", round(fare * req.people + 2 * (c1 + c2)), round(air + h1 + h2 + 2.5, 1), bool(live),
            "Google Flights" if live else "Estimate", f"{detail} Includes taxis to and from the airports.".replace("  ", " "),
            "https://www.google.com/travel/flights?q=" + quote_plus(f"flights from {start.code} to {b.code} on {req.depart} through {req.ret}")))
    return out


def ground_options(req: TripRequest, road: Road | None, from_station, to_station, r: Rates) -> list[TransportOption]:
    out, tier = [], req.hotel_tier
    if from_station and to_station and from_station.code != to_station.code:
        km = distance_km(from_station, to_station) * 1.25
        name, rate, least = CLASSES["Train"][tier]
        c1, h1 = access(req.origin, from_station, req, r)
        c2, h2 = access(req.destination, to_station, req, r)
        far = distance_km(req.destination, to_station)
        if km >= 60:
            out.append(TransportOption(
                "Train", f"Train to {to_station.name.title()} ({name})", round(2 * (max(least, km * rate) * req.people + c1 + c2)),
                round(km / 55 + h1 + h2 + 0.75, 1), False, "Estimate",
                f"{from_station.code} to {to_station.code}, then {far * 1.35:.0f} km by road. Check trains and seats on IRCTC.",
                "https://www.irctc.co.in/nget/train-search"))
    if road:
        if road.km <= 1600 and req.origin.country_code == req.destination.country_code:
            name, rate, least = CLASSES["Bus"][tier]
            out.append(TransportOption("Bus", name, round(2 * max(least, road.km * rate) * req.people), round(road.hours * 1.15 + 1, 1), False,
                                       "Estimate", f"{road.km:.0f} km by road. Check operators and seats on redBus.", "https://www.redbus.in/"))
        out.append(TransportOption(
            "Car", "Own car", round(2 * road.km * (r.fuel_per_km + r.toll_per_km) * req.vehicles), round(road.hours + road.hours // 4 * 0.5, 1), False,
            f"{road.source} + fuel rate", f"{road.km:.0f} km each way, fuel and tolls for {req.vehicles} car(s)."
            + (" Plan an overnight stop." if road.hours > 11 else ""),
            f"https://www.google.com/maps/dir/?api=1&origin={req.origin.lat},{req.origin.lon}&destination={req.destination.lat},{req.destination.lon}&travelmode=driving"))
    return out


def value(o: TransportOption, req: TripRequest) -> float:
    """Price plus the worth of the hours and holiday days spent travelling. Lower is better."""
    lost = o.hours * HOUR_VALUE[req.hotel_tier] + travel_days(o.hours) * DAY_VALUE[req.hotel_tier]
    return o.price + 2 * lost * req.people


def best(options: list[TransportOption], req: TripRequest, trip_cost: Callable[[TransportOption], int]) -> TransportOption:
    """Best value among the preferred modes that fit the budget and leave at least half the days for sightseeing."""
    ranked = sorted([o for o in options if o.mode in req.modes] or options, key=lambda o: value(o, req))
    good = [o for o in ranked if trip_cost(o) <= req.budget and sightseeing_days(req, o.hours) * 2 >= req.days]
    return (good or ranked)[0]
