from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from travel import costs, db, planner
from travel.models import TripRequest


@pytest.fixture
def trip_id(req):
    plan = planner.compose(req, planner.gather(req), costs.rates_for("Standard", "IN"))
    return db.save_trip("Test trip", plan, planner.checklist(plan))


def test_trip_round_trip(req, trip_id):
    assert TripRequest.from_dict(db.trip(trip_id).plan["request"]) == req


def test_totals_are_not_double_counted(trip_id):
    planned = db.trips().planned[0]
    for amount in (100, 250.5):
        db.add_expense(trip_id, date.today(), "Food", amount, "x")
    row = db.trips().iloc[0]
    assert (row.planned, row.spent) == (planned, 350.5)
    pv = db.planned_vs_actual(trip_id)
    assert pv.planned.sum() == planned and pv.actual.sum() == 350.5


def test_expense_must_be_positive(trip_id):
    with pytest.raises(ValueError):
        db.add_expense(trip_id, date.today(), "Food", 0)


def test_delete_removes_everything(trip_id):
    db.add_expense(trip_id, date.today(), "Food", 10)
    db.delete_trip(trip_id)
    assert db.trips().empty and db.expenses(trip_id).empty and not db.checklist(trip_id)


def test_checklist(trip_id):
    first = db.checklist(trip_id)[0]
    db.set_item(first.id, True)
    assert db.checklist(trip_id)[0].done
    db.delete_item(first.id)
    assert first.id not in [i.id for i in db.checklist(trip_id)]


def test_plan_page():
    app = AppTest.from_file("../app.py", default_timeout=60).run()
    app.sidebar.button[0].click().run()
    assert not app.exception and not app.error
    assert app.metric[0].label == "Estimated total"


def test_password_gate(monkeypatch):
    monkeypatch.setenv("TEST_KEYS", "1")
    monkeypatch.setenv("APP_PASSWORD", "open-me")
    app = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not app.sidebar.button
    app.text_input[0].input("wrong")
    app.button[0].click().run()
    assert app.error and not app.sidebar.button
    app.text_input[0].input("open-me")
    app.button[0].click().run()
    assert app.sidebar.button and not app.exception
