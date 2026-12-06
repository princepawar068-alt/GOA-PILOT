"""Tools the GoaPilot agent can call: places search, weather, budget."""
import csv
from pathlib import Path

import httpx

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "goa_places_dataset.csv"

# Editable budget assumptions (INR per person). Change these to match reality.
FOOD_PER_DAY = 600
LOCAL_TRANSPORT_PER_DAY = 400
STAY_PER_NIGHT = 900  # shared hostel / budget room split between friends


def load_places():
    with open(DATA_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["id"] = int(r["id"])
        r["cost_inr_per_person"] = int(r["cost_inr_per_person"])
        r["duration_hrs"] = float(r["duration_hrs"])
        r["lat"] = float(r["lat"])
        r["lng"] = float(r["lng"])
    return rows


PLACES = load_places()
BY_ID = {p["id"]: p for p in PLACES}


def _slim(p):
    keys = ["id", "name", "area", "region", "category", "tags", "setting",
            "cost_inr_per_person", "duration_hrs", "best_time",
            "monsoon_friendly", "notes"]
    return {k: p[k] for k in keys}


def search_places(region=None, category=None, tag=None, rain_safe_only=False,
                  max_cost=None, limit=15):
    """Filter the Goa places dataset."""
    out = []
    for p in PLACES:
        if region and p["region"].lower() != region.lower():
            continue
        if category and p["category"].lower() != category.lower():
            continue
        if tag and tag.lower() not in p["tags"].lower():
            continue
        if rain_safe_only and p["monsoon_friendly"] != "yes":
            continue
        if max_cost is not None and p["cost_inr_per_person"] > max_cost:
            continue
        out.append(_slim(p))
    return {"count": len(out), "places": out[: int(limit)]}


def get_weather(days=3, simulate_rain=False):
    """Daily forecast for Goa. If simulate_rain is True, returns heavy rain (demo mode)."""
    days = max(1, min(int(days), 7))
    if simulate_rain:
        return {
            "source": "simulated",
            "days": [{"day": i + 1, "rain_probability": 90, "rain_mm": 25,
                      "summary": "Heavy rain expected"} for i in range(days)],
        }
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": 15.49, "longitude": 73.83,
                "daily": "precipitation_probability_max,precipitation_sum,temperature_2m_max",
                "timezone": "Asia/Kolkata", "forecast_days": days,
            },
            timeout=8,
        )
        r.raise_for_status()
        d = r.json()["daily"]
        result = []
        for i in range(days):
            prob = d["precipitation_probability_max"][i] or 0
            mm = d["precipitation_sum"][i] or 0
            summary = "Rain likely" if prob >= 60 or mm >= 10 else "Mostly dry"
            result.append({"day": i + 1, "rain_probability": prob, "rain_mm": mm,
                           "max_temp_c": d["temperature_2m_max"][i], "summary": summary})
        return {"source": "open-meteo", "days": result}
    except Exception:
        return {"source": "unavailable",
                "days": [{"day": i + 1, "rain_probability": 0, "rain_mm": 0,
                          "summary": "Forecast unavailable, assuming dry"} for i in range(days)]}


def calculate_budget(place_ids, people, days):
    """Estimate cost per person and for the group."""
    people = max(1, int(people))
    days = max(1, int(days))
    activities = sum(BY_ID[i]["cost_inr_per_person"] for i in place_ids if i in BY_ID)
    food = FOOD_PER_DAY * days
    transport = LOCAL_TRANSPORT_PER_DAY * days
    stay = STAY_PER_NIGHT * max(1, days - 1)
    per_person = activities + food + transport + stay
    return {
        "people": people,
        "days": days,
        "breakdown_per_person": {"activities": activities, "food": food,
                                 "local_transport": transport, "stay": stay},
        "total_per_person": per_person,
        "total_group": per_person * people,
        "note": "Estimates only. Travel to Goa is not included.",
    }


def run_tool(name, args, ctx):
    """Dispatch a tool call from the agent."""
    if name == "search_places":
        return search_places(**args)
    if name == "get_weather":
        return get_weather(days=args.get("days", 3), simulate_rain=ctx.get("simulate_rain", False))
    if name == "calculate_budget":
        return calculate_budget(**args)
    return {"error": f"Unknown tool {name}"}
