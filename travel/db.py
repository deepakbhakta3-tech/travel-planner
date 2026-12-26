"""Database layer. SQLite by default; set DATABASE_URL to use Postgres with no code changes."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

import pandas as pd
from sqlalchemy import JSON, ForeignKey, create_engine, delete, event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from . import config


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Trip(Base):
    __tablename__ = "trips"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    depart: Mapped[date]
    ret: Mapped[date]
    budget: Mapped[int]
    people: Mapped[int]
    plan: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now)


class PlannedCost(Base):
    __tablename__ = "planned_costs"
    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    category: Mapped[str]
    amount: Mapped[int]


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    spent_on: Mapped[date]
    category: Mapped[str]
    amount: Mapped[float]
    note: Mapped[str] = mapped_column(default="")


class ChecklistItem(Base):
    __tablename__ = "checklist_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    section: Mapped[str]
    item: Mapped[str]
    done: Mapped[bool] = mapped_column(default=False)


class ApiCache(Base):
    __tablename__ = "api_cache"
    key: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    fetched_at: Mapped[datetime] = mapped_column(default=now)


@lru_cache(maxsize=4)
def _engine(url: str) -> Engine:
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            url = "postgresql+psycopg://" + url[len(old):]
    e = create_engine(url, pool_pre_ping=True)
    if e.dialect.name == "sqlite":
        event.listen(e, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(e)
    return e


def engine() -> Engine:
    return _engine(config.get("DATABASE_URL") or "sqlite:///travel.db")


# ---- API cache: a failure here must never break planning ----
def cache_get(key: str, ttl_hours: float):
    try:
        with Session(engine()) as s:
            row = s.get(ApiCache, key)
            return row.payload if row and now() - row.fetched_at < timedelta(hours=ttl_hours) else None
    except SQLAlchemyError:
        return None


def cache_put(key: str, payload) -> None:
    try:
        with Session(engine()) as s:
            s.execute(delete(ApiCache).where(ApiCache.fetched_at < now() - timedelta(days=30)))
            s.merge(ApiCache(key=key, payload=payload, fetched_at=now()))
            s.commit()
    except SQLAlchemyError:
        pass


# ---- trips ----
def save_trip(name: str, plan: dict, checklist: list[tuple[str, str]]) -> int:
    r = plan["request"]
    with Session(engine()) as s:
        trip = Trip(name=name, depart=date.fromisoformat(r["depart"]), ret=date.fromisoformat(r["ret"]),
                    budget=r["budget"], people=r["adults"] + r["children"], plan=plan)
        s.add(trip)
        s.flush()
        s.add_all(PlannedCost(trip_id=trip.id, category=c["category"], amount=c["amount"]) for c in plan["costs"])
        s.add_all(ChecklistItem(trip_id=trip.id, section=a, item=b) for a, b in checklist)
        s.commit()
        return trip.id


def trip(trip_id: int) -> Trip | None:
    with Session(engine(), expire_on_commit=False) as s:
        return s.get(Trip, trip_id)


def delete_trip(trip_id: int) -> None:
    with Session(engine()) as s:
        s.execute(delete(Trip).where(Trip.id == trip_id))
        s.commit()


def trips() -> pd.DataFrame:
    """Every trip with its planned and actual totals. Each total is summed before joining, so rows are not double counted."""
    return pd.read_sql(text("""
        SELECT t.id, t.name, t.depart, t.ret, t.people, t.budget,
               COALESCE(p.planned, 0) AS planned, COALESCE(e.spent, 0) AS spent
        FROM trips t
        LEFT JOIN (SELECT trip_id, SUM(amount) AS planned FROM planned_costs GROUP BY trip_id) p ON p.trip_id = t.id
        LEFT JOIN (SELECT trip_id, SUM(amount) AS spent FROM expenses GROUP BY trip_id) e ON e.trip_id = t.id
        ORDER BY t.depart DESC, t.id DESC"""), engine())


def planned_vs_actual(trip_id: int) -> pd.DataFrame:
    df = pd.read_sql(text("""
        SELECT category, SUM(planned) AS planned, SUM(actual) AS actual FROM (
            SELECT category, amount AS planned, 0 AS actual FROM planned_costs WHERE trip_id = :t
            UNION ALL
            SELECT category, 0, amount FROM expenses WHERE trip_id = :t
        ) x GROUP BY category"""), engine(), params={"t": trip_id})
    df["left"] = df.planned - df.actual
    return df


# ---- expenses and checklist ----
def expenses(trip_id: int) -> pd.DataFrame:
    return pd.read_sql(select(Expense).where(Expense.trip_id == trip_id).order_by(Expense.spent_on.desc(), Expense.id.desc()), engine())


def add_expense(trip_id: int, spent_on: date, category: str, amount: float, note: str = "") -> None:
    if amount <= 0:
        raise ValueError("Amount must be above zero.")
    with Session(engine()) as s:
        s.add(Expense(trip_id=trip_id, spent_on=spent_on, category=category, amount=amount, note=note.strip()))
        s.commit()


def delete_expense(expense_id: int) -> None:
    with Session(engine()) as s:
        s.execute(delete(Expense).where(Expense.id == expense_id))
        s.commit()


def checklist(trip_id: int) -> list[ChecklistItem]:
    with Session(engine(), expire_on_commit=False) as s:
        return list(s.scalars(select(ChecklistItem).where(ChecklistItem.trip_id == trip_id).order_by(ChecklistItem.id)))


def add_item(trip_id: int, section: str, item: str) -> None:
    with Session(engine()) as s:
        s.add(ChecklistItem(trip_id=trip_id, section=section, item=item.strip()))
        s.commit()


def set_item(item_id: int, done: bool) -> None:
    with Session(engine()) as s:
        if row := s.get(ChecklistItem, item_id):
            row.done = done
            s.commit()


def delete_item(item_id: int) -> None:
    with Session(engine()) as s:
        s.execute(delete(ChecklistItem).where(ChecklistItem.id == item_id))
        s.commit()
