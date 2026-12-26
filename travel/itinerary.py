"""Turn a list of attractions into a day-by-day schedule."""
from datetime import date
from urllib.parse import quote_plus

from .costs import travel_days
from .models import Attraction, TransportOption, TripRequest, distance_km


def rank(a: Attraction, interests: list[str]) -> float:
    return a.score + 2 * len(set(a.interests) & set(interests))


def gap(a: Attraction, b: Attraction) -> float:
    """Kilometres between two places, or a guess when coordinates are missing."""
    if a.area and a.area == b.area:
        return 0
    if a.lat is not None and b.lat is not None:
        return distance_km(a, b)
    return 15


def build(req: TripRequest, places: list[Attraction], transport: TransportOption) -> list[dict]:
    t, n = travel_days(transport.hours), req.days
    pool = sorted(places, key=lambda a: -rank(a, req.interests))
    evenings = [a for a in pool if a.evening]
    days = []
    journey = f"{transport.mode} from {req.origin.name} to {req.destination.name}"
    ideas = f"https://www.google.com/maps/search/?api=1&query={quote_plus('things to do in ' + req.destination.label)}"

    def take(d: date, limit: float, near: Attraction | None) -> Attraction | None:
        """Best open place that fits the time left. Being close to the last stop counts."""
        fits = [a for a in pool if not a.evening and a.hours <= limit and a.open_on(d) and not (near and gap(a, near) > 25)]
        if not fits:
            return None
        pick = max(fits, key=lambda a: rank(a, req.interests) - (gap(a, near) / 5 if near else 0))
        pool.remove(pick)
        return pick

    def stop(when, a):
        return {"when": when, "what": a.name, "note": a.note, "link": a.link, "hidden": a.hidden, "hours": a.hours}

    def plain(when, what):
        return {"when": when, "what": what, "note": "", "link": "", "hidden": False, "hours": 0}

    for i, d in enumerate(req.dates):
        out_leg, back_leg = i < max(t, 1), i >= n - max(t, 1)
        if n == 1:
            title, stops, left = "Day trip", [plain("Morning", f"{journey}")], max(0, 10 - 2 * transport.hours)
        elif t and i < t:
            title, stops, left = "Travel day", [plain("All day", f"{journey}, about {transport.hours:.0f} hours door to door")], 0
        elif t and i >= n - t:
            title, stops, left = "Return journey", [plain("All day", f"Travel home to {req.origin.name}")], 0
        elif out_leg:
            title, stops, left = "Arrival", [plain("Morning", f"{journey}, then check in")], 4
        elif back_leg:
            title, stops, left = "Last day", [], 3
        else:
            title, stops, left = "", [], 8

        last, areas = None, []
        while left >= 1 and (a := take(d, left, last)):
            used = sum(s["hours"] for s in stops)
            when = "Full day" if a.hours >= 6 else "Afternoon" if (out_leg and not t) or used >= 3 else "Morning"
            stops.append(stop(when, a))
            left -= a.hours + 0.5
            last = a
            areas.append(a.area)
        if last:
            title = title or " and ".join(dict.fromkeys(filter(None, areas))) or f"Around {req.destination.name}"
        if not stops:
            stops.append(plain("Morning", "Free time to rest, shop or go back to a favourite place") if places
                         else plain("Morning", f"Explore {req.destination.name}") | {"link": ideas})
        if back_leg and not t:
            stops.append(plain("Evening", f"Travel home to {req.origin.name}"))
        elif not t or (t <= i < n - t):
            # Prefer an evening spot in the same area
            open_now = [a for a in evenings if a.open_on(d)]
            near = [a for a in open_now if last and gap(a, last) <= 20]
            if near or open_now:
                a = (near or open_now)[0]
                evenings.remove(a)
                stops.append(stop("Evening", a))
            else:
                stops.append(plain("Evening", "Dinner and an easy evening"))
        days.append({"date": d.isoformat(), "title": title or f"Around {req.destination.name}", "stops": stops})
    return days
