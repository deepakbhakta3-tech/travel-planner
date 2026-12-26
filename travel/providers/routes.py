"""Road distance and time: Google Routes when a key is set, otherwise the public OSRM server."""
from .. import config
from ..http import ProviderError, fetch
from ..models import Place, Road, distance_km

# OSRM assumes free-flowing roads. Delhi to Manali comes back as about 7 hours; 10 or more is normal.
OSRM_TIME_FACTOR = 1.4


def google(a: Place, b: Place) -> Road:
    def point(p):
        return {"location": {"latLng": {"latitude": p.lat, "longitude": p.lon}}}

    data = fetch("Google Routes", "https://routes.googleapis.com/directions/v2:computeRoutes",
                 body={"origin": point(a), "destination": point(b), "travelMode": "DRIVE", "polylineEncoding": "GEO_JSON_LINESTRING"},
                 headers={"X-Goog-Api-Key": config.get("GOOGLE_MAPS_API_KEY"),
                          "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.geoJsonLinestring"})
    if not data.get("routes"):
        raise ProviderError("Google Routes found no road between these places.")
    r = data["routes"][0]
    path = r.get("polyline", {}).get("geoJsonLinestring", {}).get("coordinates", [])
    return Road(r["distanceMeters"] / 1000, float(r["duration"].rstrip("s")) / 3600, "Google Routes", path[:: max(1, len(path) // 400)])


def osrm(a: Place, b: Place) -> Road:
    data = fetch("OSRM", f"https://router.project-osrm.org/route/v1/driving/{a.lon},{a.lat};{b.lon},{b.lat}",
                 params={"overview": "simplified", "geometries": "geojson"}, ttl_hours=24 * 30)
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ProviderError("No road route found between these places.")
    r = data["routes"][0]
    return Road(r["distance"] / 1000, r["duration"] / 3600 * OSRM_TIME_FACTOR, "OpenStreetMap (OSRM)", r["geometry"]["coordinates"])


def road(a: Place, b: Place) -> tuple[Road | None, list[str]]:
    notes = []
    for provider in ([google] if config.get("GOOGLE_MAPS_API_KEY") else []) + [osrm]:
        try:
            r = provider(a, b)
            # A route far longer than the straight line means a sea or closed border is in the way
            if r.km > 4 * distance_km(a, b) + 100:
                return None, notes + ["No practical road route, so only flights are compared."]
            return r, notes
        except ProviderError as e:
            notes.append(str(e))
    if a.country_code and a.country_code == b.country_code:
        km = distance_km(a, b) * 1.35
        return Road(km, km / 45, "Distance estimate"), notes + ["Road distance is estimated from the straight-line distance."]
    return None, ["No road route was found between these places, so only flights are compared."]
