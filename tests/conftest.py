import os
from datetime import date, timedelta

import pytest
import requests

from travel import db
from travel.models import Place, TripRequest

DELHI = Place("Delhi", 28.6519, 77.2315, "Delhi", "India", "IN")
MANALI = Place("Manali", 32.2432, 77.1892, "Himachal Pradesh", "India", "IN")


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.ok = data, status, status < 400

    def json(self):
        return self.data


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Every test gets an empty database, no keys and no network."""
    if url := os.environ.get("TEST_DATABASE_URL"):  # run the same tests on Postgres
        monkeypatch.setenv("DATABASE_URL", url)
        db.Base.metadata.drop_all(db.engine())
        db.Base.metadata.create_all(db.engine())
    else:
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setattr("travel.config.get", lambda n: os.environ.get(n, "") if n == "DATABASE_URL" or os.environ.get("TEST_KEYS") else "")

    def offline(*a, **k):
        raise requests.ConnectionError("offline https://x?api_key=SECRET")
    monkeypatch.setattr(requests, "request", offline)


@pytest.fixture
def req():
    start = date.today() + timedelta(days=40)
    return TripRequest(DELHI, MANALI, start, start + timedelta(days=5), 2, 1, 60000, interests=["Mountains", "Nature"])
