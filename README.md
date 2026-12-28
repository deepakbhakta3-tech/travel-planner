# Travel planner and budget tracker

Enter where you are going, your dates, travellers and budget. The app compares flights, trains, buses and driving, picks a stay, writes a day-by-day schedule, costs every day in rupees, and suggests cheaper versions of the same trip. Save a trip to track real spending against the plan and work through a checklist.

Built with Python, Streamlit, Pandas, SQLAlchemy and Plotly.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Tested on Python 3.13. It works without any API keys.

## What is live and what is estimated

Every price in the app is marked **Live** or **Estimate**.

| Data | Without keys | With a key |
|---|---|---|
| Place search, weather | Open-Meteo, live | same |
| Road route | OpenStreetMap (OSRM), live | Google Routes |
| Attractions | Built-in guide for 12 Indian destinations, OpenStreetMap elsewhere | Google Places adds ratings |
| Flights and hotels | Estimate | Google Flights and Hotels through SerpApi |
| Trains and buses | Estimate | Estimate: no official public API for fares and seats was found |
| Trip notes | Off | Written by Claude |

Estimates come from the rates in `travel/costs.py`. They are starting points, not quotes, and you can edit them in the app.

## Add keys (optional)

Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in what you have. That file is ignored by git. Never commit keys.

- `SERPAPI_KEY`: each new plan uses 2 searches; repeats within 6 hours come from the cache.
- `GOOGLE_MAPS_API_KEY`: enable Routes API and Places API (New). Needs a billing account. Set a daily quota.
- `ANTHROPIC_API_KEY`: used only when you press the button. Uses Claude Opus 5.6, which needs 30-day data retention on your Anthropic organization. If its safety checks decline a request, the API retries on a fallback model.

## Put it online

1. Create a free Postgres database (for example Neon or Supabase) and copy its connection string. Do not skip this: cloud hosts can wipe the SQLite file when the app restarts.
2. Push this folder to GitHub, then create an app from it on [Streamlit Community Cloud](https://share.streamlit.io) with `app.py` as the main file.
3. In the app's secrets, set `DATABASE_URL`, `APP_PASSWORD` and any API keys.

`APP_PASSWORD` matters. The app has one shared set of trips, so without it anyone with the link can read and delete them and use up your API quota.

## How it fits together

```
app.py               password check and page menu
views/               the two pages: plan.py and trips.py
travel/planner.py    gather() calls the APIs; compose() is pure calculation
travel/transport.py  door-to-door options and which one is best value
travel/costs.py      all rates, the budget and the daily split
travel/itinerary.py  schedule: groups places by area, skips closed days and seasons
travel/db.py         tables and SQL reports, SQLite or Postgres
travel/ai.py         optional Claude notes; it never changes the numbers
travel/providers/    one file per outside service
```

If a service fails, the planner says so and uses an estimate instead.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Tests use no network. To run them on Postgres, set `TEST_DATABASE_URL` to an **empty test database**: its tables are dropped before each test.

## Known limits

- The attraction guide was written by hand. Check opening days, permits and road conditions before you go.
- Train options use the nearest main station, not a timetable.
- Hotels are priced for two adults a room. Large families should check room sizes.

## Live Demo

[Open Travel Planner](https://travel-planner-gugnopugv5hl4jjwcqc7jn.streamlit.app/)


## Data and services

- Airports: [OurAirports](https://ourairports.com/data/) (public domain). Stations: [datameet/railways](https://github.com/datameet/railways) (CC0, 2016).
- Maps and attractions: © OpenStreetMap contributors, ODbL. Weather and place search: Open-Meteo.
- The free Open-Meteo, OSRM and Overpass servers are for light, personal use. Read their terms before using this commercially.
