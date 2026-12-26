"""Rebuild travel/data/airports.csv and stations.csv from public datasets.

Usage: python scripts/build_data.py
Sources: OurAirports (public domain) and datameet/railways (2016 snapshot).
"""
import collections
import io
from pathlib import Path

import pandas as pd
import requests

RAW = "https://raw.githubusercontent.com"
OUT = Path(__file__).resolve().parent.parent / "travel" / "data"
MOUNTAIN_RAILWAY = {"SML", "DJ"}  # toy trains: slow, and not on the main network
MIN_TRAINS = 10  # trains that start or end here: a simple proxy for a useful long-distance station


def airports() -> pd.DataFrame:
    text = requests.get(f"{RAW}/davidmegginson/ourairports-data/main/airports.csv", timeout=90).text
    # keep_default_na=False: "NA" is North America and Namibia here, not a missing value
    df = pd.read_csv(io.StringIO(text), keep_default_na=False)
    df = df[(df.scheduled_service == "yes") & (df.iata_code != "") & df.type.isin(["large_airport", "medium_airport"])]
    df = df.rename(columns={"iata_code": "code", "latitude_deg": "lat", "longitude_deg": "lon",
                            "iso_country": "country", "municipality": "city"})
    df["large"] = (df.type == "large_airport").astype(int)
    return df[["code", "name", "city", "country", "lat", "lon", "large"]].sort_values("code")


def stations() -> pd.DataFrame:
    base = f"{RAW}/datameet/railways/master"
    trains = requests.get(f"{base}/trains.json", timeout=120).json()["features"]
    count = collections.Counter()
    for t in trains:
        count[t["properties"].get("from_station_code")] += 1
        count[t["properties"].get("to_station_code")] += 1
    rows = []
    for s in requests.get(f"{base}/stations.json", timeout=90).json()["features"]:
        code = s["properties"]["code"]
        if s["geometry"] and code not in MOUNTAIN_RAILWAY and count[code] >= MIN_TRAINS:
            lon, lat = s["geometry"]["coordinates"]
            rows.append((code, s["properties"]["name"], s["properties"]["state"], round(lat, 5), round(lon, 5), count[code]))
    return pd.DataFrame(rows, columns=["code", "name", "state", "lat", "lon", "trains"]).sort_values("code")


if __name__ == "__main__":
    for name, build in (("airports", airports), ("stations", stations)):
        df = build()
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(name, len(df))
