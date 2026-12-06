"""GoaPilot agent: Claude with tool calling, plus a no-LLM fallback for demo safety."""
import json
import os
import re

import anthropic

from .tools import BY_ID, PLACES, calculate_budget, run_tool

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
MAX_STEPS = 8

SYSTEM_PROMPT = """You are GoaPilot, a trip-planning agent for tourists in Goa, India.

Workflow (always follow it):
1. Understand the request: number of days, number of people, budget per person (INR), interests.
2. Call get_weather for the number of days.
3. Call search_places to find candidates. Pick places ONLY from search results (use their ids).
   - If any day has rain (rain_probability >= 60), use rain_safe_only=true for that day and
     prefer indoor places, heritage, museums and markets. Do NOT schedule monsoon_friendly=no places on rainy days.
4. Keep each day geographically clustered (same region where possible) and 3 to 4 stops per day.
5. Call calculate_budget with ALL chosen place ids (repeat ids if repeated), people and days.
   If total_per_person exceeds the user's budget, swap expensive places for cheaper ones and recalculate.
6. Reply with ONLY a JSON object, no markdown, in this exact shape:
{
  "summary": "2 short sentences in simple English or Hinglish",
  "replanned_due_to_rain": true or false,
  "days": [
    {"day": 1, "theme": "short theme", "weather": "short weather note",
     "stops": [{"place_id": 1, "time": "10:00", "note": "one short tip"}]}
  ],
  "budget": <copy the calculate_budget result and add "within_budget": true or false>
}
"""

TOOLS = [
    {
        "name": "search_places",
        "description": "Search the curated Goa places dataset. Returns places with ids, costs, and monsoon_friendly flags.",
        "input_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string", "enum": ["North", "Central", "South"]},
                "category": {"type": "string",
                             "description": "beach, heritage, market, nightlife, activity, nature, museum, viewpoint, experience"},
                "tag": {"type": "string", "description": "single keyword, e.g. sunset, party, quiet"},
                "rain_safe_only": {"type": "boolean"},
                "max_cost": {"type": "integer", "description": "max cost per person in INR"},
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "name": "get_weather",
        "description": "Get the daily weather forecast for Goa for the next N days.",
        "input_schema": {
            "type": "object",
            "properties": {"days": {"type": "integer"}},
            "required": ["days"],
        },
    },
    {
        "name": "calculate_budget",
        "description": "Estimate total cost per person and for the group for the chosen places.",
        "input_schema": {
            "type": "object",
            "properties": {
                "place_ids": {"type": "array", "items": {"type": "integer"}},
                "people": {"type": "integer"},
                "days": {"type": "integer"},
            },
            "required": ["place_ids", "people", "days"],
        },
    },
]


def _extract_json(text):
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Agent did not return JSON")
    return json.loads(text[start: end + 1])


def _enrich(plan):
    """Attach place details (name, coordinates) to each stop for the UI."""
    for day in plan.get("days", []):
        for stop in day.get("stops", []):
            p = BY_ID.get(int(stop["place_id"]))
            if p:
                stop.update({"name": p["name"], "region": p["region"], "category": p["category"],
                             "lat": p["lat"], "lng": p["lng"],
                             "cost_inr_per_person": p["cost_inr_per_person"],
                             "monsoon_friendly": p["monsoon_friendly"]})
    return plan


def run_agent(prompt, simulate_rain=False):
    ctx = {"simulate_rain": simulate_rain}
    try:
        client = anthropic.Anthropic()
        messages = [{"role": "user", "content": prompt}]
        trace = []
        for _ in range(MAX_STEPS):
            resp = client.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM_PROMPT,
                                          tools=TOOLS, messages=messages)
            if resp.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": resp.content})
                results = []
                for block in resp.content:
                    if block.type == "tool_use":
                        trace.append(block.name)
                        out = run_tool(block.name, block.input, ctx)
                        results.append({"type": "tool_result", "tool_use_id": block.id,
                                        "content": json.dumps(out)})
                messages.append({"role": "user", "content": results})
            else:
                text = "".join(b.text for b in resp.content if b.type == "text")
                plan = _enrich(_extract_json(text))
                plan["agent_trace"] = trace
                plan["fallback"] = False
                plan["simulated_rain"] = simulate_rain
                return plan
        raise RuntimeError("Agent exceeded max steps")
    except Exception as e:
        print(f"[agent] falling back to rule-based plan: {e}")
        return fallback_plan(prompt, simulate_rain)


def fallback_plan(prompt, simulate_rain=False):
    """Rule-based plan with no LLM. Keeps the demo alive if the API or network fails."""
    m_days = re.search(r"(\d+)\s*(?:din|day)", prompt, re.I)
    m_ppl = re.search(r"(\d+)\s*(?:log|people|persons|friends|dost|pax)", prompt, re.I)
    days = int(m_days.group(1)) if m_days else 3
    people = int(m_ppl.group(1)) if m_ppl else 4
    days = max(1, min(days, 5))
    regions = ["North", "Central", "South", "North", "Central"]
    slots = ["10:00", "14:00", "18:00"]
    chosen_ids, plan_days, used = [], [], set()
    for d in range(days):
        ok = lambda p: p["id"] not in used and (not simulate_rain or p["monsoon_friendly"] == "yes")
        pool = [p for p in PLACES if p["region"] == regions[d] and ok(p)]
        if len(pool) < 3:  # not enough in this region (e.g. rain), borrow from anywhere
            pool += [p for p in PLACES if p not in pool and ok(p)]
        pool = sorted(pool, key=lambda p: p["cost_inr_per_person"])[:3]
        used.update(p["id"] for p in pool)
        stops = []
        for slot, p in zip(slots, pool):
            chosen_ids.append(p["id"])
            stops.append({"place_id": p["id"], "time": slot, "note": p["notes"]})
        plan_days.append({"day": d + 1, "theme": f"{regions[d]} Goa",
                          "weather": "Heavy rain (simulated)" if simulate_rain else "Forecast not checked (demo mode)",
                          "stops": stops})
    budget = calculate_budget(chosen_ids, people, days)
    m_bud = re.search(r"(\d[\d,]*)\s*(?:per person|each|pp|/person)", prompt.replace("\u20b9", ""), re.I)
    limit = int(m_bud.group(1).replace(",", "")) if m_bud else None
    budget["within_budget"] = True if limit is None else budget["total_per_person"] <= limit
    plan = {"summary": "Demo-mode plan (AI unavailable). Rain-safe places only." if simulate_rain
            else "Demo-mode plan (AI unavailable). Clustered by region.",
            "replanned_due_to_rain": simulate_rain, "days": plan_days, "budget": budget,
            "agent_trace": [], "fallback": True, "simulated_rain": simulate_rain}
    return _enrich(plan)
