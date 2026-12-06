"""Phone-number + OTP login, WhatsApp hook, saved trips.

DATABASE:
  - DATABASE_URL set ho (Vercel/Neon Postgres) -> Postgres use hota hai
  - DATABASE_URL khali ho (laptop par)          -> SQLite file (data/goapilot.db)

DEMO MODE (default): OTP API response me wapas aata hai aur screen par dikhta hai.
Real WhatsApp: .env me DEMO_MODE=false karo aur send_whatsapp() me Twilio/Meta ka code daalo.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
USE_PG = DATABASE_URL.startswith("postgres")
ON_VERCEL = bool(os.getenv("VERCEL"))

# Vercel par file system sirf /tmp me likhne deta hai (wo bhi temporary). Isliye Postgres zaroori hai.
DB_FILE = Path("/tmp/goapilot.db") if ON_VERCEL else Path(__file__).resolve().parent.parent / "data" / "goapilot.db"
if ON_VERCEL and not USE_PG:
    print("[warn] DATABASE_URL set nahi hai. Vercel par users/trips temporary rahenge. Neon Postgres jodo.")

DEMO_MODE = os.getenv("DEMO_MODE", "true").lower() == "true"
OTP_TTL = 300        # OTP 5 minute me expire
OTP_COOLDOWN = 20    # naya OTP maangne se pehle 20 second wait
MAX_ATTEMPTS = 5     # galat OTP ki limit
router = APIRouter(prefix="/api")

if USE_PG:
    import psycopg
    from psycopg.rows import dict_row


# ---------- Database (SQLite aur Postgres dono ek jaise use hote hain) ----------
class Conn:
    """Chhota wrapper: q(sql, params) chalao. SQL me ? likho, Postgres ke liye apne aap %s ban jaata hai."""

    def __init__(self):
        if USE_PG:
            self.c = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        else:
            self.c = sqlite3.connect(DB_FILE)
            self.c.row_factory = sqlite3.Row

    def q(self, sql, params=()):
        return self.c.execute(sql.replace("?", "%s") if USE_PG else sql, params)

    def commit(self):
        self.c.commit()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        # Error aaye to rollback, warna commit (HTTPException bhi rollback karta hai)
        self.c.commit() if exc_type is None else self.c.rollback()
        self.c.close()


def db():
    return Conn()


def init_db():
    pk = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY"
    real = "DOUBLE PRECISION" if USE_PG else "REAL"
    with db() as c:
        c.q(f"CREATE TABLE IF NOT EXISTS users(id {pk}, phone TEXT UNIQUE, name TEXT, "
            f"wa_linked INTEGER DEFAULT 0, created TEXT)")
        c.q(f"CREATE TABLE IF NOT EXISTS otps(phone TEXT PRIMARY KEY, code_hash TEXT, "
            f"expires {real}, attempts INTEGER, created {real})")
        c.q("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER)")
        c.q(f"CREATE TABLE IF NOT EXISTS trips(id {pk}, user_id INTEGER, title TEXT, prompt TEXT, "
            f"plan TEXT, created TEXT)")


init_db()


# ---------- Helpers ----------
def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())


def clean_phone(raw):
    """'98765 43210' -> '+919876543210'. 10 digit ho to India (+91) maan lete hain."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        digits = "91" + digits
    if not 11 <= len(digits) <= 15:
        raise HTTPException(400, "Enter a valid phone number (10 digits for India)")
    return "+" + digits


def hash_code(phone, code):
    return hashlib.sha256(f"{phone}:{code}".encode()).hexdigest()


def send_whatsapp(phone, text):
    """WhatsApp message bhejne ki jagah. DEMO me sirf console/log me print hota hai.

    REAL banane ke liye yahan Twilio ya Meta WhatsApp Cloud API ka call daalo, jaise:
        client.messages.create(from_="whatsapp:+14155238886", to=f"whatsapp:{phone}", body=text)
    """
    print(f"[whatsapp demo] to {phone}: {text}")


def user_view(c, user_id):
    u = c.q("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    n = c.q("SELECT COUNT(*) AS n FROM trips WHERE user_id = ?", (user_id,)).fetchone()["n"]
    return {"phone": u["phone"], "name": u["name"], "wa_linked": bool(u["wa_linked"]), "trip_count": n}


# ---------- Request models ----------
class OtpRequest(BaseModel):
    phone: str


class OtpVerify(BaseModel):
    phone: str
    code: str
    name: str = ""


class ProfileReq(BaseModel):
    name: str


class LinkReq(BaseModel):
    linked: bool


class TripReq(BaseModel):
    title: str
    prompt: str
    plan: dict


# ---------- Logged-in user nikalne ki dependency ----------
def current_user(authorization: str = Header(None)):
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Please log in")
    with db() as c:
        row = c.q("SELECT user_id FROM sessions WHERE token = ?", (token,)).fetchone()
    if not row:
        raise HTTPException(401, "Session expired, please log in again")
    return {"id": row["user_id"], "token": token}


# ---------- Login: step 1 (OTP maango) ----------
@router.post("/otp/request")
def otp_request(req: OtpRequest):
    phone = clean_phone(req.phone)
    now = time.time()
    with db() as c:
        old = c.q("SELECT created FROM otps WHERE phone = ?", (phone,)).fetchone()
        if old and now - old["created"] < OTP_COOLDOWN:
            raise HTTPException(429, f"Wait {int(OTP_COOLDOWN - (now - old['created']))} seconds before asking for a new code")
        code = f"{secrets.randbelow(10**6):06d}"
        c.q("INSERT INTO otps(phone, code_hash, expires, attempts, created) VALUES(?,?,?,?,?) "
            "ON CONFLICT(phone) DO UPDATE SET code_hash = excluded.code_hash, expires = excluded.expires, "
            "attempts = excluded.attempts, created = excluded.created",
            (phone, hash_code(phone, code), now + OTP_TTL, 0, now))
        is_new = c.q("SELECT 1 AS x FROM users WHERE phone = ?", (phone,)).fetchone() is None
    send_whatsapp(phone, f"Your GoaPilot code is {code}. It expires in 5 minutes.")
    return {"sent": True, "phone": phone, "is_new": is_new,
            "demo_code": code if DEMO_MODE else None}


# ---------- Login: step 2 (OTP check) ----------
@router.post("/otp/verify")
def otp_verify(req: OtpVerify):
    phone = clean_phone(req.phone)
    with db() as c:
        row = c.q("SELECT * FROM otps WHERE phone = ?", (phone,)).fetchone()
        if not row or time.time() > row["expires"]:
            raise HTTPException(400, "Code expired. Ask for a new one.")
        if row["attempts"] >= MAX_ATTEMPTS:
            raise HTTPException(429, "Too many wrong tries. Ask for a new code.")
        if not hmac.compare_digest(row["code_hash"], hash_code(phone, req.code.strip())):
            c.q("UPDATE otps SET attempts = attempts + 1 WHERE phone = ?", (phone,))
            c.commit()   # error se pehle save karo, warna galat try ginti me nahi aati
            raise HTTPException(400, "Wrong code. Check the code and try again.")
        c.q("DELETE FROM otps WHERE phone = ?", (phone,))

        u = c.q("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
        if u:
            user_id = u["id"]
        else:
            user_id = c.q("INSERT INTO users(phone, name, created) VALUES(?,?,?) RETURNING id",
                          (phone, req.name.strip()[:40] or "Traveller", now_str())).fetchone()["id"]
        token = secrets.token_urlsafe(32)
        c.q("INSERT INTO sessions(token, user_id) VALUES(?,?)", (token, user_id))
        return {"token": token, "user": user_view(c, user_id)}


# ---------- Profile ----------
@router.get("/me")
def me(user=Depends(current_user)):
    with db() as c:
        return user_view(c, user["id"])


@router.patch("/me")
def update_me(req: ProfileReq, user=Depends(current_user)):
    name = req.name.strip()[:40]
    if not name:
        raise HTTPException(400, "Name cannot be empty")
    with db() as c:
        c.q("UPDATE users SET name = ? WHERE id = ?", (name, user["id"]))
        return user_view(c, user["id"])


@router.post("/logout")
def logout(user=Depends(current_user)):
    with db() as c:
        c.q("DELETE FROM sessions WHERE token = ?", (user["token"],))
    return {"ok": True}


# ---------- WhatsApp connect (demo: sirf flag badalta hai aur ek welcome message "bhejta" hai) ----------
@router.post("/whatsapp/link")
def whatsapp_link(req: LinkReq, user=Depends(current_user)):
    with db() as c:
        c.q("UPDATE users SET wa_linked = ? WHERE id = ?", (int(req.linked), user["id"]))
        v = user_view(c, user["id"])
    if req.linked:
        send_whatsapp(v["phone"], "GoaPilot is connected. Send me your trip idea here anytime.")
    return v


# ---------- Saved trips ----------
@router.get("/trips")
def list_trips(user=Depends(current_user)):
    with db() as c:
        rows = c.q("SELECT id, title, prompt, plan, created FROM trips WHERE user_id = ? "
                   "ORDER BY id DESC", (user["id"],)).fetchall()
    return [{"id": r["id"], "title": r["title"], "prompt": r["prompt"], "created": r["created"],
             "plan": json.loads(r["plan"])} for r in rows]


@router.post("/trips")
def save_trip(req: TripReq, user=Depends(current_user)):
    with db() as c:
        new_id = c.q("INSERT INTO trips(user_id, title, prompt, plan, created) VALUES(?,?,?,?,?) RETURNING id",
                     (user["id"], req.title[:80], req.prompt, json.dumps(req.plan), now_str())).fetchone()["id"]
    return {"id": new_id}


@router.delete("/trips/{trip_id}")
def delete_trip(trip_id: int, user=Depends(current_user)):
    with db() as c:
        c.q("DELETE FROM trips WHERE id = ? AND user_id = ?", (trip_id, user["id"]))
    return {"ok": True}
