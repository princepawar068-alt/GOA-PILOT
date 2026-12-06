# GoaPilot

AI trip agent for Goa. It plans a trip from one sentence, checks the weather, and re-plans when it rains.

## How it works
```
User request -> Claude agent -> tools (search_places, get_weather, calculate_budget) -> JSON plan -> UI (timeline + map)
```
- `backend/agent.py`: agent loop (Claude tool calling) and a no-AI fallback plan for demo safety
- `backend/tools.py`: places search over the CSV, Open-Meteo weather, budget calculator
- `backend/main.py`: FastAPI server (`POST /api/plan`) that also serves the frontend
- `public/index.html`: chat input, timeline, Leaflet map, rain toggle, share link
- `data/goa_places_dataset.csv`: your curated Goa places (the main edge, keep improving it)

## Run it
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then put your ANTHROPIC_API_KEY inside
uvicorn backend.main:app --reload
```
Open http://127.0.0.1:8000

## Demo script
1. Click "Plan my trip" with the default request
2. Show the map, timeline and budget
3. Tick "Simulate rain tomorrow": the plan re-plans to rain-safe places
4. Click "Copy share link" and open it in a new tab

## Demo safety
If the AI call fails (no key, no internet), the app automatically returns a rule-based plan
labelled "Demo mode". Rehearse with and without it, and keep a backup screen recording.

## To do (in priority order)
1. Verify coordinates and prices in the CSV, add 8 to 10 food and cafe places
2. Add a `meal` category and ask the agent to schedule lunch and dinner
3. Telegram bot (python-telegram-bot) calling the same `run_agent`
4. Tune `FOOD_PER_DAY`, `STAY_PER_NIGHT` in `backend/tools.py`


## Deploy on Vercel
1. Push this folder to a GitHub repo (`.env` and `.venv` are already git-ignored).
2. vercel.com > Add New > Project > import the repo. Vercel detects FastAPI from `app.py` and `requirements.txt`.
3. Project > Storage > add a Neon Postgres database (Marketplace). It adds `DATABASE_URL` for you.
4. Project > Settings > Environment Variables: add `ANTHROPIC_API_KEY` and `DEMO_MODE=true`.
5. Redeploy, then open the live URL and log in with a test number.

How it works on Vercel: `public/` is served by the CDN, `/api/*` runs `backend/main.py` as a Vercel Function.
Without `DATABASE_URL`, users and trips are stored in a temporary file and will disappear.
Use fake phone numbers on the public demo: the demo OTP is shown on screen.
