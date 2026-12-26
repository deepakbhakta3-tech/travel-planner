from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

from travel import ai, config, costs, db, planner
from travel.http import ProviderError
from travel.models import CATEGORIES, INTERESTS, MODES, TIERS, TransportOption, TripRequest, rs
from travel.providers import places

COLORS = dict(zip(CATEGORIES, ["#0b6b63", "#e08a1e", "#7aa95c", "#3f7cac", "#b5533c", "#9aa5a3"]))
SHOW = {"over": st.error, "close": st.warning, "ok": st.success}


def pick_place(title: str, default: str, key: str):
    name = st.text_input(title, default, key=f"{key}_text")
    found = places.search(name)
    if not found:
        st.caption("No match. Check the spelling, or try the nearest city.")
        return None
    return st.selectbox(f"Confirm {title.lower()}", found, format_func=lambda p: p.label, key=f"{key}_pick")


with st.sidebar:
    st.header("Your trip")
    origin = pick_place("Starting from", "Delhi", "origin")
    destination = pick_place("Going to", "Manali", "destination")
    soon = date.today() + timedelta(days=14)
    c1, c2 = st.columns(2)
    depart = c1.date_input("Departure", soon, min_value=date.today(), format="DD/MM/YYYY")
    ret = c2.date_input("Return", max(soon + timedelta(days=5), depart), min_value=depart, format="DD/MM/YYYY")
    c1, c2 = st.columns(2)
    adults = c1.number_input("Adults", 1, 20, 2)
    children = c2.number_input("Children", 0, 20, 0)
    budget = st.number_input("Total budget (₹)", 1000, 10_000_000, 60_000, step=5000)
    modes = st.pills("Preferred transport", MODES, default=MODES, selection_mode="multi")
    tier = st.segmented_control("Hotel", TIERS, default="Standard", required=True)
    interests = st.pills("Interests", INTERESTS, default=["Nature", "Mountains"], selection_mode="multi")
    go = st.button("Plan my trip", type="primary", width="stretch", disabled=not (origin and destination))

st.title("Travel planner")

if go:
    req = TripRequest(origin, destination, depart, ret, adults, children, budget, modes or MODES, tier, interests)
    if errors := req.problems():
        for e in errors:
            st.error(e)
        st.stop()
    with st.spinner("Checking routes, prices, weather and places to visit..."):
        st.session_state.trip = (req, planner.gather(req))
    for k in ("transport_pick", "hotel_pick", "ai_notes", "saved_id"):
        st.session_state.pop(k, None)

if "trip" not in st.session_state:
    st.write("Fill in your trip on the left (on a phone, tap the arrows at the top left) and choose **Plan my trip**. You will get travel options, a stay, a daily schedule and a full budget.")
    st.stop()

req, data = st.session_state.trip
base = costs.rates_for(req.hotel_tier, req.destination.country_code)
trip_key = f"{req.destination.label}{req.depart}{req.hotel_tier}"

st.subheader(f"{req.origin.name} to {req.destination.name}")
st.caption(f"{req.depart:%d %b} to {req.ret:%d %b %Y}, {req.days} days, {req.people} travellers, {req.hotel_tier.lower()} stay")

with st.expander("Change cost assumptions"):
    st.caption("Estimates start from these amounts. Edit any that do not match how you travel.")
    a, b, c, d = st.columns(4)
    rates = costs.Rates(
        hotel=a.number_input("Room per night", 0, 500_000, base.hotel, 100, key=f"r1{trip_key}", help="Used when no live hotel price is available"),
        food=b.number_input("Food per adult per day", 0, 100_000, base.food, 50, key=f"r2{trip_key}"),
        local=c.number_input("Local transport per day", 0, 100_000, base.local, 100, key=f"r3{trip_key}"),
        activities=d.number_input("Activities per adult per day", 0, 100_000, base.activities, 50, key=f"r4{trip_key}"),
        misc_percent=a.number_input("Safety margin (%)", 0, 50, base.misc_percent, key=f"r5{trip_key}"),
        fuel_per_km=b.number_input("Fuel per km", 0.0, 100.0, base.fuel_per_km, 0.5, key=f"r6{trip_key}"),
        toll_per_km=c.number_input("Tolls per km", 0.0, 100.0, base.toll_per_km, 0.1, key=f"r7{trip_key}"),
        taxi_per_km=d.number_input("Taxi per km", 0.0, 500.0, base.taxi_per_km, 1.0, key=f"r8{trip_key}"))

try:
    plan = planner.compose(req, data, rates)
except ProviderError as e:
    st.error(str(e))
    st.stop()

options = {o["label"]: TransportOption(**o) for o in plan["options"]}
hotels = {h.name: h for h in ([planner.typical_hotel(req, req.hotel_tier, rates)] if not data.hotels else sorted(data.hotels, key=lambda h: h.room_night)[:15])}
a, b = st.columns(2)
t_name = a.selectbox("Transport", list(options), index=list(options).index(plan["transport"]["label"]), key="transport_pick",
                     format_func=lambda n: f"{n}: {rs(options[n].price)}, {options[n].hours:.0f} h each way")
h_name = b.selectbox("Stay", list(hotels), index=list(hotels).index(plan["hotel"]["name"]) if plan["hotel"]["name"] in hotels else 0, key="hotel_pick",
                     format_func=lambda n: f"{n}: {rs(hotels[n].room_night)} a night")
plan = planner.compose(req, data, rates, options[t_name], hotels[h_name])

m = st.columns(4)
m[0].metric("Estimated total", rs(plan["total"]))
m[1].metric("Per person", rs(plan["per_person"]))
m[2].metric("Your budget", rs(req.budget))
m[3].metric("Left over" if plan["remaining"] >= 0 else "Over budget", rs(abs(plan["remaining"])))
SHOW[plan["alert"]["level"]](plan["alert"]["message"].replace("$", "\\$"))
for w in plan["warnings"]:
    st.warning(w)
if data.notes:
    st.info(" ".join(data.notes))

days_tab, travel_tab, stay_tab, budget_tab, save_tab, ai_tab = st.tabs(["Daily plan", "Transport", "Stays", "Budget", "Spend less", "AI notes"])

with days_tab:
    for i, day in enumerate(plan["days"], 1):
        with st.container(border=True):
            left, right = st.columns([4, 1])
            left.markdown(f"**Day {i}, {date.fromisoformat(day['date']):%a %d %b}: {day['title']}**")
            right.markdown(f"**{rs(day['total'])}**")
            if w := day["weather"]:
                left.caption(f"{w['sky']}, {w['min']:.0f} to {w['max']:.0f} °C, {w['rain'] or 0}% chance of rain or snow")
            for s in day["stops"]:
                name = f"[{s['what']}]({s['link']})" if s["link"] else s["what"]
                left.markdown(f"{s['when']}: {name}" + (" :green-badge[Lesser known]" if s["hidden"] else "") + (f"  \n:gray[{s['note']}]" if s["note"] else ""))
    others = [x for x in data.attractions if x.name not in {s["what"] for d in plan["days"] for s in d["stops"]} and x.open_on(req.depart)][:12]
    if others:
        with st.expander("More places if you have time"):
            for x in others:
                st.markdown(f"[{x.name}]({x.link})" + (" :green-badge[Lesser known]" if x.hidden else "") + (f": {x.note}" if x.note else ""))

with travel_tab:
    df = pd.DataFrame(plan["options"])
    st.dataframe(pd.DataFrame({"Option": df.label, "Price for all": df.price.map(rs), "Hours each way": df.hours, "Price type": df.live.map({True: "Live", False: "Estimate"}),
                               "Details": df.detail, "Book": df.link}), hide_index=True, width="stretch", column_config={"Book": st.column_config.LinkColumn(display_text="Open")})
    st.caption("Prices are round trip and door to door for the whole group.")
    if data.road and data.road.path:
        st.markdown(f"**Road route: {data.road.km:.0f} km, about {data.road.hours:.0f} hours** from {data.road.source}")
        ends = [{"p": [p.lon, p.lat], "name": p.name} for p in (req.origin, req.destination)]
        lon, lat = (sum(e["p"][k] for e in ends) / 2 for k in (0, 1))
        st.pydeck_chart(pdk.Deck(map_style=None, initial_view_state=pdk.ViewState(longitude=lon, latitude=lat, zoom=max(3, 8.5 - data.road.km / 350)), layers=[
            pdk.Layer("PathLayer", [{"path": data.road.path}], get_path="path", get_color=[11, 107, 99], width_min_pixels=4),
            pdk.Layer("ScatterplotLayer", ends, get_position="p", get_fill_color=[224, 138, 30], radius_min_pixels=8),
            pdk.Layer("TextLayer", ends, get_position="p", get_text="name", get_size=15, get_pixel_offset=[0, -20], get_color=[21, 33, 31])]))

with stay_tab:
    rows = list(hotels.values()) + [planner.typical_hotel(req, x) for x in TIERS if data.hotels or x != req.hotel_tier]
    nights = costs.hotel_nights(req, plan["transport"]["hours"])
    st.dataframe(pd.DataFrame([{"Stay": h.name, "Type": h.tier, "Room per night": rs(h.room_night), "Your stay": rs(h.room_night * req.rooms * nights),
                                "Rating": h.rating, "Reviews": h.reviews, "Price type": "Live" if h.live else "Estimate", "Look up": h.link} for h in rows]),
                 hide_index=True, width="stretch", column_config={"Look up": st.column_config.LinkColumn(display_text="Open")})
    st.caption(f"Your stay is {req.rooms} room(s) for {nights} night(s).")
    if not data.hotels:
        st.caption("These are typical prices, not named hotels. Add a SerpApi key to see real hotels, ratings and prices for your dates.")

with budget_tab:
    df = pd.DataFrame(plan["costs"])
    left, right = st.columns([3, 2])
    left.dataframe(pd.DataFrame({"Category": df.category, "Amount": df.amount.map(rs), "How it is worked out": df.basis, "Price type": df.live.map({True: "Live", False: "Estimate"})}),
                   hide_index=True, width="stretch")
    fig = px.bar(df.sort_values("amount"), x="amount", y="category", orientation="h", text=df.sort_values("amount").amount.map(rs), color="category", color_discrete_map=COLORS)
    fig.update_layout(showlegend=False, height=280, margin={"l": 0, "r": 50, "t": 0, "b": 0}, xaxis_visible=False, yaxis_title=None)
    fig.update_traces(textposition="outside", cliponaxis=False)
    right.plotly_chart(fig, width="stretch")
    per_day = pd.DataFrame([{"Day": f"{i}. {date.fromisoformat(d['date']):%d %b}", **d["costs"], "Total": d["total"]} for i, d in enumerate(plan["days"], 1)])
    st.markdown("**Cost by day**")
    st.dataframe(per_day.style.format({c: rs for c in [*CATEGORIES, "Total"]}), hide_index=True, width="stretch")
    st.download_button("Download daily costs (CSV)", per_day.to_csv(index=False).encode("utf-8-sig"), "trip-costs.csv", "text/csv")

with save_tab:
    if not plan["alternatives"]:
        st.write("This is already the lowest-cost version of this trip.")
    for x in reversed(plan["alternatives"]):
        with st.container(border=True):
            left, right = st.columns([3, 1])
            left.markdown(f"**{x['title']}**  \n{x['how']}")
            right.markdown(f"**Save {rs(x['saving'])}**  \nTotal {rs(x['total'])}" + ("  \n:green-badge[Within budget]" if x["fits"] else ""))

with ai_tab:
    if not config.get("ANTHROPIC_API_KEY"):
        st.write("Add an Anthropic API key to get a trip overview, a tip for each day, local food ideas and things to watch out for. The rest of the app works without it.")
    else:
        if st.button("Write notes for this trip"):
            with st.spinner("Writing..."):
                try:
                    st.session_state.ai_notes = ai.notes(plan).model_dump()
                except ai.AIError as e:
                    st.error(str(e))
        if n := st.session_state.get("ai_notes"):
            st.write(n["overview"])
            for tip in n["day_tips"]:
                st.markdown(f"**Day {tip['day']}:** {tip['tip']}")
            for title, key in (("Local food", "local_food"), ("Ways to save", "saving_tips"), ("Watch out for", "watch_out")):
                st.markdown(f"**{title}**\n" + "\n".join(f"- {x}" for x in n[key]))
            st.caption("Written by AI. Check anything important before you travel.")

st.divider()
with st.form("save"):
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    name = a.text_input("Trip name", f"{req.destination.name} {req.depart:%b %Y}")
    if b.form_submit_button("Save to My trips", type="primary", width="stretch"):
        st.session_state.saved_id = db.save_trip(name.strip() or req.destination.name, plan | {"ai_notes": st.session_state.get("ai_notes")}, planner.checklist(plan))
if st.session_state.get("saved_id"):
    st.success("Trip saved. You can now track spending and tick off your checklist.")
    st.page_link("views/trips.py", label="Open My trips", icon=":material/luggage:")
