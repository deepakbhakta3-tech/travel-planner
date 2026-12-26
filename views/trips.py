from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from travel import costs, db
from travel.models import CATEGORIES, rs

SHOW = {"over": st.error, "close": st.warning, "ok": st.success}


st.title("My trips")
trips = db.trips()
if trips.empty:
    st.write("No saved trips yet. Plan one, then choose **Save to My trips**.")
    st.page_link("views/plan.py", label="Plan a trip", icon=":material/map:")
    st.stop()

ids = trips.id.tolist()
saved = st.session_state.pop("saved_id", None)
if saved in ids:
    st.session_state.trip_id = saved
trip_id = st.selectbox("Trip", ids, key="trip_id", format_func=lambda i: trips.set_index("id").name[i])
row = trips.set_index("id").loc[trip_id]
trip = db.trip(trip_id)

m = st.columns(4)
m[0].metric("Budget", rs(row.budget))
m[1].metric("Planned", rs(row.planned))
m[2].metric("Spent so far", rs(row.spent))
m[3].metric("Budget left", rs(row.budget - row.spent))
if row.spent:
    level, message = costs.alert(row.budget, row.spent, "Spending")
    SHOW[level](message)
    if trip.depart <= date.today() < trip.ret and level != "over":
        # Bookings are paid up front, so only daily spending is projected forward
        ex = db.expenses(trip_id)
        running = ex[~ex.category.isin(["Transport", "Hotel"])].amount.sum()
        gone, total = (date.today() - trip.depart).days + 1, (trip.ret - trip.depart).days + 1
        forecast = row.spent + running / gone * (total - gone)
        if forecast > row.budget:
            st.warning(f"At this pace the trip will cost about {rs(forecast)}, which is {rs(forecast - row.budget)} over budget.")
elif row.planned > row.budget:
    st.warning(costs.alert(row.budget, row.planned, "Planned cost")[1])

spend, check, plan_tab, manage = st.tabs(["Spending", "Checklist", "Schedule", "Manage"])

with spend:
    with st.form("expense", clear_on_submit=True):
        a, b, c, d = st.columns([1, 1.3, 1, 2])
        when = a.date_input("Date", date.today(), format="DD/MM/YYYY")
        category = b.selectbox("Category", CATEGORIES, index=2)
        amount = c.number_input("Amount (₹)", min_value=0.0, step=100.0, value=None, placeholder="0")
        note = d.text_input("Note", max_chars=200)
        if st.form_submit_button("Add expense", type="primary"):
            if amount:
                db.add_expense(trip_id, when, category, amount, note)
                st.rerun()
            st.error("Enter an amount above ₹0.")
    pv = db.planned_vs_actual(trip_id).set_index("category").reindex(CATEGORIES, fill_value=0).reset_index()
    fig = go.Figure([go.Bar(name="Planned", x=pv.category, y=pv.planned, marker_color="#b9d5d0"), go.Bar(name="Spent", x=pv.category, y=pv.actual, marker_color="#0b6b63")])
    fig.update_layout(height=300, margin={"l": 0, "r": 0, "t": 10, "b": 0}, legend={"orientation": "h", "y": 1.12}, yaxis_tickprefix="₹")
    st.plotly_chart(fig, width="stretch")
    st.dataframe(pd.DataFrame({"Category": pv.category, "Planned": pv.planned.map(rs), "Spent": pv.actual.map(rs), "Left": pv.left.map(rs)}), hide_index=True, width="stretch")
    ex = db.expenses(trip_id)
    if not ex.empty:
        st.markdown("**Expenses**")
        for e in ex.itertuples():
            a, b, c = st.columns([5, 2, 1], vertical_alignment="center")
            a.text(f"{pd.to_datetime(e.spent_on):%d %b}  {e.category}" + (f": {e.note}" if e.note else ""))
            b.markdown(f"**{rs(e.amount)}**")
            if c.button("Delete", key=f"x{e.id}"):
                db.delete_expense(e.id)
                st.rerun()
        # A leading apostrophe stops a spreadsheet from running a note as a formula
        out = ex[["spent_on", "category", "amount", "note"]].assign(note=ex.note.map(lambda s: "'" + s if s[:1] in "=+-@" and s else s))
        st.download_button("Download expenses (CSV)", out.to_csv(index=False).encode("utf-8-sig"), "expenses.csv", "text/csv")

with check:
    items = db.checklist(trip_id)
    done = sum(i.done for i in items)
    if items:
        st.progress(done / len(items), f"{done} of {len(items)} done")
    for section in dict.fromkeys(i.section for i in items):
        st.markdown(f"**{section}**")
        for i in (x for x in items if x.section == section):
            a, b = st.columns([6, 1], vertical_alignment="center")
            a.checkbox(i.item, i.done, key=f"c{i.id}", on_change=lambda n=i.id: db.set_item(n, st.session_state[f"c{n}"]))
            if b.button("Remove", key=f"d{i.id}"):
                db.delete_item(i.id)
                st.rerun()
    with st.form("item", clear_on_submit=True):
        a, b = st.columns([1, 3])
        section = a.selectbox("Section", ["Bookings", "Documents", "Packing", "Before you leave"])
        text = b.text_input("New item", max_chars=200)
        if st.form_submit_button("Add to checklist") and text.strip():
            db.add_item(trip_id, section, text)
            st.rerun()

with plan_tab:
    st.caption(f"{trip.plan['transport']['label']}, {trip.plan['hotel']['name']}. Prices as they were when you saved the trip.")
    for i, d in enumerate(trip.plan["days"], 1):
        st.markdown(f"**Day {i}, {date.fromisoformat(d['date']):%a %d %b}: {d['title']}** ({rs(d['total'])})")
        for s in d["stops"]:
            st.markdown(f"- {s['when']}: " + (f"[{s['what']}]({s['link']})" if s["link"] else s["what"]))
    if n := trip.plan.get("ai_notes"):
        st.markdown("**AI notes**")
        st.write(n["overview"])
        for tip in n["day_tips"]:
            st.markdown(f"- Day {tip['day']}: {tip['tip']}")

with manage:
    st.write("Deleting a trip also deletes its expenses and checklist.")
    sure = st.checkbox("Yes, delete this trip", key=f"sure{trip_id}")
    if st.button("Delete trip", disabled=not sure):
        db.delete_trip(trip_id)
        del st.session_state["trip_id"]
        st.rerun()
