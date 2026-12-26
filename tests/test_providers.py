"""Paid services are tested against replies in the shape their documentation shows."""
from types import SimpleNamespace

import anthropic
import pytest
import requests

from travel import ai, costs, planner
from travel.http import ProviderError
from travel.providers import attractions, places, routes, serp

from .conftest import DELHI, MANALI, Reply

FLIGHTS = {"best_flights": [{"flights": [
    {"departure_airport": {"id": "DEL", "time": "2027-02-01 06:10"}, "arrival_airport": {"id": "IXC", "time": "2027-02-01 07:15"}, "duration": 65, "airline": "IndiGo"}],
    "total_duration": 65, "price": 6400, "type": "Round trip"}], "other_flights": [{"flights": [], "price": 10}]}
HOTELS = {"properties": [
    {"name": "Hill View", "rate_per_night": {"extracted_lowest": 2900}, "overall_rating": 4.5, "reviews": 320, "link": "https://example.com"},
    {"name": "Pricey", "rate_per_night": {"extracted_lowest": 8000}, "overall_rating": 4.9}, {"name": "No price"}]}


@pytest.fixture
def keys(monkeypatch):
    for k in ("TEST_KEYS", "SERPAPI_KEY", "GOOGLE_MAPS_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "SECRET")


def test_live_prices_reach_the_budget(keys, monkeypatch, req):
    sent = []

    def fake(method, url, **k):
        sent.append((url, k))
        engine = k["params"].get("engine")
        if engine:
            return Reply(FLIGHTS if engine == "google_flights" else HOTELS)
        raise requests.ConnectionError
    monkeypatch.setattr(requests, "request", fake)
    plan = planner.compose(req, planner.gather(req), costs.rates_for("Standard", "IN"))
    flight = next(o for o in plan["options"] if o["live"])
    assert flight["price"] >= 6400 * 3 and "IndiGo" in flight["detail"]
    assert plan["hotel"]["name"] == "Hill View" and plan["hotel"]["live"]
    assert next(c for c in plan["costs"] if c["category"] == "Hotel")["amount"] == 2900 * 5
    calls = len([1 for u, _ in sent if "serpapi" in u])
    planner.gather(req)  # the second run is served from the cache
    assert len([1 for u, _ in sent if "serpapi" in u]) == calls == 2


def test_serpapi_no_results(keys, monkeypatch, req):
    monkeypatch.setattr(requests, "request", lambda *a, **k: Reply({"error": "Google Flights hasn't returned any results"}))
    with pytest.raises(ProviderError, match="no results"):
        serp.flights(["DEL"], ["IXC"], req.depart, req.ret)


@pytest.mark.parametrize("status,word", [(401, "API key"), (429, "limit"), (500, "500")])
def test_http_errors_are_clear(keys, monkeypatch, req, status, word):
    monkeypatch.setattr(requests, "request", lambda *a, **k: Reply({}, status))
    with pytest.raises(ProviderError, match=word) as e:
        serp.flights(["DEL"], ["IXC"], req.depart, req.ret)
    assert "SECRET" not in str(e.value)


def test_unexpected_reply_does_not_break_planning(keys, monkeypatch, req):
    monkeypatch.setattr(requests, "request", lambda m, u, **k: Reply({"properties": [{"name": "x", "rate_per_night": "odd"}], "best_flights": [{"flights": [{}], "price": 1}]}))
    data = planner.gather(req)
    assert any("unexpected format" in n for n in data.notes)
    assert planner.compose(req, data, costs.rates_for("Standard", "IN"))["total"] > 0


def test_google_routes(keys, monkeypatch):
    def fake(method, url, **k):
        assert k["headers"]["X-Goog-Api-Key"] == "SECRET" and "routes.duration" in k["headers"]["X-Goog-FieldMask"]
        return Reply({"routes": [{"distanceMeters": 530000, "duration": "39600s", "polyline": {"geoJsonLinestring": {"coordinates": [[77, 28], [77, 32]]}}}]})
    monkeypatch.setattr(requests, "request", fake)
    road, notes = routes.road(DELHI, MANALI)
    assert (road.km, road.hours, notes) == (530, 11, [])


def test_google_places(keys, monkeypatch):
    monkeypatch.setattr(requests, "request", lambda *a, **k: Reply({"places": [
        {"displayName": {"text": "Quiet Falls"}, "location": {"latitude": 32.2, "longitude": 77.1}, "rating": 4.7, "userRatingCount": 150, "googleMapsUri": "https://maps.google.com/x"}]}))
    found = attractions.from_google(MANALI, ["Nature", "Mountains"])
    assert len(found) == 1 and found[0].hidden and found[0].interests == ["Nature", "Mountains"]


def test_openstreetmap(monkeypatch):
    monkeypatch.setattr(requests, "request", lambda *a, **k: Reply({"elements": [
        {"type": "way", "center": {"lat": 1, "lon": 2}, "tags": {"name": "Old Fort", "historic": "fort", "wikidata": "Q1"}}, {"type": "node", "lat": 1, "lon": 2, "tags": {}}]}))
    found = attractions.from_osm(MANALI, ["Culture"])
    assert [(a.name, a.interests, a.hidden) for a in found] == [("Old Fort", ["Culture"], False)]


def test_manali_means_the_hill_station_first():
    assert places.search("manali")[0].region == "Himachal Pradesh"


def test_guide_data_is_valid():
    assert len(places.guide()) == 12
    for g in places.guide():
        found = attractions.from_guide(places.search(g["name"])[0])
        assert len(found) >= 7, g["name"]


@pytest.mark.parametrize("stop,ok", [("end_turn", True), ("refusal", False), ("max_tokens", False), ("schema_enforcement_failed", False)])
def test_ai_notes(keys, monkeypatch, req, stop, ok):
    good = ai.TripNotes(overview="Nice", day_tips=[], local_food=[], saving_tips=[], watch_out=[])

    class Fake:
        def __init__(self, **k):
            self.beta = SimpleNamespace(messages=SimpleNamespace(parse=lambda **k: SimpleNamespace(stop_reason=stop, parsed_output=good)))
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    plan = planner.compose(req, planner.TripData(from_airports=places.airports_for(DELHI), to_airports=places.airports_for(MANALI)), costs.rates_for("Standard", "IN"))
    if ok:
        assert ai.notes(plan).overview == "Nice"
    else:
        with pytest.raises(ai.AIError):
            ai.notes(plan)
