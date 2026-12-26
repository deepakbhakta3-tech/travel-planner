from dataclasses import replace
from datetime import date

import pytest

from travel import costs, itinerary, planner
from travel.models import TIERS, Attraction, TransportOption, rs


def option(mode="Bus", hours=5.0, price=5000):
    return TransportOption(mode, mode, price, hours, False, "Estimate")


@pytest.mark.parametrize("hours,days", [(3, 0), (7, 0), (7.1, 1), (18, 1), (18.5, 2), (42, 2), (43, 3)])
def test_travel_days(hours, days):
    assert costs.travel_days(hours) == days


@pytest.mark.parametrize("adults,children,rooms", [(1, 0, 1), (2, 1, 1), (2, 2, 2), (3, 0, 2), (4, 2, 2)])
def test_rooms(req, adults, children, rooms):
    assert replace(req, adults=adults, children=children).rooms == rooms


@pytest.mark.parametrize("nights", [0, 1, 2, 5, 9])
@pytest.mark.parametrize("hours", [2, 12, 36])
@pytest.mark.parametrize("tier", TIERS)
def test_daily_costs_add_up_to_total(req, nights, hours, tier):
    r = replace(req, ret=date.fromordinal(req.depart.toordinal() + nights), hotel_tier=tier)
    rates = costs.rates_for(tier, "IN")
    rows = costs.budget(r, option(hours=hours, price=5001), planner.typical_hotel(r, tier), rates)
    days = costs.daily(r, rows, hours)
    assert len(days) == nights + 1
    assert sum(sum(d.values()) for d in days) == sum(c["amount"] for c in rows)


def test_budget_by_hand(req):
    rates = costs.Rates(hotel=1000, food=100, local=500, activities=200, misc_percent=10)
    r = replace(req, children=0)
    rows = {c["category"]: c["amount"] for c in costs.budget(r, option(), planner.typical_hotel(replace(r, depart=date(2030, 3, 1), ret=date(2030, 3, 6)), "Budget", rates), rates)}
    assert rows == {"Transport": 5000, "Hotel": 5000, "Food": 1200, "Local transport": 3000, "Activities": 2400, "Miscellaneous": 1660}


def test_alert_levels():
    assert costs.alert(100, 101)[0] == "over"
    assert costs.alert(100, 90)[0] == "close"
    assert costs.alert(100, 89)[0] == "ok"
    assert "₹1,25,000 over" in costs.alert(100000, 225000)[1]


def test_rupee_format():
    assert [rs(x) for x in (0, 999, 1000, 125000, 12345678, -4500)] == ["₹0", "₹999", "₹1,000", "₹1,25,000", "₹1,23,45,678", "-₹4,500"]


def test_places_are_not_repeated_or_closed(req):
    friday = Attraction("Closed Friday", ["Culture"], closed_days=[4])
    winter = Attraction("Closed all year", ["Nature"], closed_months=list(range(1, 13)))
    places = [friday, winter] + [Attraction(f"P{i}", ["Nature"], evening=i % 5 == 0) for i in range(20)]
    days = itinerary.build(replace(req, ret=date.fromordinal(req.depart.toordinal() + 9)), places, option())
    seen = [(s["what"], date.fromisoformat(d["date"])) for d in days for s in d["stops"]]
    names = [n for n, _ in seen if n[0] == "P" or "Closed" in n]
    assert len(names) == len(set(names)) > 8
    assert "Closed all year" not in names
    assert all(d.weekday() != 4 for n, d in seen if n == "Closed Friday")


def test_invalid_requests(req):
    assert replace(req, depart=date(2020, 1, 1)).problems()
    assert replace(req, ret=date(2020, 1, 1)).problems()
    assert replace(req, destination=req.origin).problems()
    assert not req.problems()


def test_offline_plan_is_complete(req):
    """With every service down, the user still gets a full, labelled estimate."""
    data = planner.gather(req)
    plan = planner.compose(req, data, costs.rates_for("Standard", "IN"))
    assert data.notes
    assert "SECRET" not in str(data.notes)
    assert {o["mode"] for o in plan["options"]} == {"Flight", "Train", "Bus", "Car"}
    assert not any(o["live"] for o in plan["options"])
    assert plan["total"] == sum(d["total"] for d in plan["days"])
    assert plan["remaining"] == req.budget - plan["total"]
    assert plan["alternatives"] and all(a["total"] < plan["total"] for a in plan["alternatives"])
    assert data.to_station.code in ("CDG", "KLK")


def test_long_journey_is_not_chosen_for_a_short_trip(req):
    chosen = planner.transport.best([option("Train", 36, 9000), option("Flight", 6, 30000)], req, lambda o: 50000)
    assert chosen.mode == "Flight"
