# app/config.py

import os
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_ROLE = os.getenv("SUPABASE_SERVICE_ROLE")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

BOT_TITLE = os.getenv("BOT_TITLE", "El-Yurt Umidi — FAQs")

# Comma-separated list of admin Telegram IDs
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}

# Managers group chat id (negative for supergroups): e.g. -1001234567890
MANAGERS_CHAT_ID = -4832252511

if not TELEGRAM_BOT_TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
if not SUPABASE_URL or not SUPABASE_ANON_KEY:
    raise RuntimeError("SUPABASE_URL / SUPABASE_ANON_KEY missing")

HEADERS_READ = {
    "apikey": SUPABASE_ANON_KEY,
    "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
    "Accept": "application/json",
}
HEADERS_WRITE = {
    "apikey": SUPABASE_SERVICE_ROLE or "",
    "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE or ''}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}