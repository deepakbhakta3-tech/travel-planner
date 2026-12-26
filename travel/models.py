from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

MODES = ["Flight", "Train", "Bus", "Car"]
TIERS = ["Budget", "Standard", "Luxury"]
INTERESTS = ["Nature", "Adventure", "Mountains", "Beaches", "Culture"]
CATEGORIES = ["Transport", "Hotel", "Food", "Local transport", "Activities", "Miscellaneous"]


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float
    region: str = ""
    country: str = ""
    country_code: str = ""

    @property
    def label(self) -> str:
        return ", ".join(dict.fromkeys(p for p in (self.name, self.region, self.country) if p))


@dataclass
class TripRequest:
    origin: Place
    destination: Place
    depart: date
    ret: date
    adults: int
    children: int
    budget: int
    modes: list[str] = field(default_factory=lambda: list(MODES))
    hotel_tier: str = "Standard"
    interests: list[str] = field(default_factory=list)

    @property
    def nights(self) -> int:
        return (self.ret - self.depart).days

    @property
    def days(self) -> int:
        return self.nights + 1

    @property
    def people(self) -> int:
        return self.adults + self.children

    @property
    def rooms(self) -> int:
        """Two adults per room, and at most three people including children."""
        return max(math.ceil(self.adults / 2), math.ceil(self.people / 3))

    @property
    def vehicles(self) -> int:
        return math.ceil(self.people / 4)

    @property
    def dates(self) -> list[date]:
        return [self.depart + timedelta(days=i) for i in range(self.days)]

    def problems(self, today: date | None = None) -> list[str]:
        out = []
        if self.depart < (today or date.today()):
            out.append("Departure date is in the past.")
        if self.ret < self.depart:
            out.append("Return date is before the departure date.")
        if self.nights > 60:
            out.append("Trips longer than 60 nights are not supported.")
        if self.adults < 1:
            out.append("At least one adult is needed.")
        if self.budget <= 0:
            out.append("Enter a budget above ₹0.")
        if distance_km(self.origin, self.destination) < 5:
            out.append("Starting point and destination are the same place.")
        return out

    def to_dict(self) -> dict:
        return asdict(self) | {"depart": self.depart.isoformat(), "ret": self.ret.isoformat()}

    @classmethod
    def from_dict(cls, d: dict) -> TripRequest:
        return cls(**(d | {"origin": Place(**d["origin"]), "destination": Place(**d["destination"]),
                           "depart": date.fromisoformat(d["depart"]), "ret": date.fromisoformat(d["ret"])}))


@dataclass
class Road:
    km: float
    hours: float
    source: str
    path: list = field(default_factory=list)  # [[lon, lat], ...]


@dataclass
class TransportOption:
    mode: str
    label: str
    price: int      # whole group, round trip, door to door, INR
    hours: float    # one way, door to door
    live: bool      # True when the main fare came from an API
    source: str
    detail: str = ""
    link: str = ""


@dataclass
class Hotel:
    name: str
    tier: str
    room_night: int  # INR per room per night
    live: bool
    source: str
    rating: float | None = None
    reviews: int | None = None
    link: str = ""


@dataclass
class Attraction:
    name: str
    interests: list[str]
    hours: float = 2
    hidden: bool = False
    area: str = ""
    lat: float | None = None
    lon: float | None = None
    evening: bool = False
    closed_days: list[int] = field(default_factory=list)    # Monday = 0
    closed_months: list[int] = field(default_factory=list)
    note: str = ""
    source: str = "Built-in guide"
    link: str = ""
    score: float = 0

    def open_on(self, d: date) -> bool:
        return d.weekday() not in self.closed_days and d.month not in self.closed_months


def distance_km(a, b) -> float:
    """Straight-line distance between two objects that have .lat and .lon."""
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b.lon - a.lon) / 2) ** 2
    return 12742 * math.asin(min(1, math.sqrt(h)))


def rs(n: float) -> str:
    """₹1,25,000 style grouping."""
    s = str(abs(round(n)))
    if len(s) > 3:
        head, s = s[:-3], s[-3:]
        while head:
            head, s = head[:-2], head[-2:] + "," + s
    return ("-" if n < 0 else "") + "₹" + s
