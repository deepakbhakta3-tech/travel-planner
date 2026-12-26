"""Things to do: Google Places when a key is set, plus the built-in guide and OpenStreetMap."""
from urllib.parse import quote_plus

from .. import config
from ..http import ProviderError, fetch
from ..models import Attraction, Place, distance_km
from .places import guide

GOOGLE_QUERY = {"Nature": "nature spots and waterfalls", "Adventure": "adventure activities", "Mountains": "mountain viewpoints",
                "Beaches": "beaches", "Culture": "historic and cultural sights"}
OSM_FILTERS = {"Nature": ['"natural"="waterfall"', '"waterway"="waterfall"', '"boundary"="national_park"', '"tourism"="viewpoint"'],
               "Adventure": ['"sport"~"climbing|rafting|paragliding"', '"tourism"="theme_park"'],
               "Mountains": ['"natural"="peak"', '"tourism"="viewpoint"'], "Beaches": ['"natural"="beach"'],
               "Culture": ['"tourism"~"^(attraction|museum)$"', '"historic"~"^(fort|castle|monument|ruins)$"']}


def link(name: str, place: Place) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(f'{name}, {place.label}')}"


def from_guide(place: Place) -> list[Attraction]:
    for g in guide():
        if g["name"].lower() == place.name.lower() and distance_km(place, Place("", g["lat"], g["lon"])) < 60:
            return [Attraction(**{k: v for k, v in a.items() if k != "first"}, link=link(a["name"], place),
                               score=9 if a.get("first") else 3) for a in g["attractions"]]
    return []


def from_google(place: Place, interests: list[str]) -> list[Attraction]:
    found: dict[str, Attraction] = {}
    for interest in interests:
        data = fetch("Google Places", "https://places.googleapis.com/v1/places:searchText",
                     body={"textQuery": f"{GOOGLE_QUERY[interest]} in {place.label}", "pageSize": 12,
                           "locationBias": {"circle": {"center": {"latitude": place.lat, "longitude": place.lon}, "radius": 40000}}},
                     headers={"X-Goog-Api-Key": config.get("GOOGLE_MAPS_API_KEY"),
                              "X-Goog-FieldMask": "places.displayName,places.location,places.rating,places.userRatingCount,places.googleMapsUri"})
        for p in data.get("places") or []:
            name, loc = p["displayName"]["text"], p.get("location")
            if name in found:
                found[name].interests.append(interest)
            elif loc:
                rating, reviews = p.get("rating") or 0, p.get("userRatingCount") or 0
                found[name] = Attraction(name, [interest], lat=loc["latitude"], lon=loc["longitude"], source="Google Places",
                                         hidden=rating >= 4.4 and 20 <= reviews < 800, score=rating / 2 + min(reviews, 5000) / 5000,
                                         note=f"Rated {rating} by {reviews:,} people" if reviews else "", link=p.get("googleMapsUri", ""))
    return list(found.values())


def from_osm(place: Place, interests: list[str]) -> list[Attraction]:
    around = f"(around:25000,{place.lat:.4f},{place.lon:.4f})"
    parts = "".join(f'nwr[{f}]["name"]{around};' for i in interests for f in OSM_FILTERS[i])
    data = fetch("OpenStreetMap", "https://overpass-api.de/api/interpreter", form={"data": f"[out:json][timeout:20];({parts});out center tags 150;"},
                 ttl_hours=24 * 30, timeout=25)
    out = []
    for e in data.get("elements") or []:
        t, pos = e.get("tags", {}), e.get("center") or e
        name = t.get("name:en") or t.get("name")
        if not name or "lat" not in pos:
            continue
        kinds = [i for i, words in {"Nature": ("waterfall", "national_park", "viewpoint"), "Mountains": ("peak", "viewpoint"), "Beaches": ("beach",),
                                    "Adventure": ("climbing", "rafting", "paragliding", "theme_park"),
                                    "Culture": ("attraction", "museum", "fort", "castle", "monument", "ruins")}.items()
                 if any(w in t.values() for w in words)]
        known = "wikidata" in t or "wikipedia" in t
        out.append(Attraction(name, kinds or [interests[0]], hidden=not known, lat=pos["lat"], lon=pos["lon"], source="OpenStreetMap",
                              link=link(name, place), score=2 if known else 0.5))
    return out


def find(place: Place, interests: list[str]) -> tuple[list[Attraction], list[str]]:
    notes, found = [], from_guide(place)
    sources = [from_google] if config.get("GOOGLE_MAPS_API_KEY") else []
    # OpenStreetMap fills in where neither Google nor the guide has enough
    for source in sources + ([from_osm] if len(found) < 8 else []):
        if source is from_osm and len(found) >= 12:
            break
        try:
            seen = {a.name.lower() for a in found}
            found += [a for a in source(place, interests) if a.name.lower() not in seen]
        except ProviderError as e:
            notes.append(str(e))
    return found, notes
