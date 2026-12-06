"""FastAPI server: auth + /api/plan.

Laptop par: frontend ki files (public/ folder) yahi se serve hoti hain.
Vercel par: public/ folder Vercel ka CDN apne aap serve karta hai, isliye yahan mount nahi karte.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from .agent import run_agent  # noqa: E402
from .auth import current_user, router as auth_router  # noqa: E402

PUBLIC = Path(__file__).resolve().parent.parent / "public"

app = FastAPI(title="GoaPilot")
app.include_router(auth_router)          # /api/otp/request, /api/otp/verify, /api/trips ...


class PlanRequest(BaseModel):
    prompt: str
    simulate_rain: bool = False


@app.post("/api/plan")
def plan(req: PlanRequest, user=Depends(current_user)):   # sirf logged-in user plan bana sakta hai
    if not req.prompt.strip():
        raise HTTPException(400, "Prompt is empty")
    return run_agent(req.prompt, req.simulate_rain)


if not os.getenv("VERCEL"):
    app.mount("/", StaticFiles(directory=PUBLIC, html=True), name="public")
