# app/utils.py

import html
import re
from telegram import Update
import requests
import logging
from telegram.ext import ContextTypes
from .config import ADMIN_IDS, SUPABASE_URL, SUPABASE_SERVICE_ROLE

def slugify(txt: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (txt or "").strip().lower()).strip("-")
    return s or "group"


def is_admin(update: Update) -> bool:
    u = update.effective_user
    return bool(u and u.id in ADMIN_IDS)


def require_admin(update: Update) -> bool:
    if not is_admin(update):
        which = update.callback_query or update.message
        if which:
            which.reply_text("⛔️ Admins only.")
        return False
    return True


def escape_name(first: str | None, last: str | None) -> str:
    sender = " ".join(filter(None, [first, last])) or "User"
    return html.escape(sender)

# ---------- Registration gate helpers ----------

def _is_private(update: Update) -> bool:
    chat = update.effective_chat
    return bool(chat and chat.type == "private")

def _tg_uid(update) -> int | None:
    u = update.effective_user
    return u.id if u else None

def is_registered(telegram_user_id: int) -> bool:
    """
    Fast Supabase REST check: app_users by telegram_user_id (limit 1).
    Uses SERVICE_ROLE so RLS won't block the lookup.
    """
    try:
        url = f"{SUPABASE_URL}/rest/v1/app_users"
        params = {
            "select": "id",
            "telegram_user_id": f"eq.{telegram_user_id}",
            "limit": 1,
        }
        headers = {
            "apikey": SUPABASE_SERVICE_ROLE,
            "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE}",
        }
        r = requests.get(url, params=params, headers=headers, timeout=6)
        r.raise_for_status()
        data = r.json()
        return bool(data)
    except Exception:
        logging.exception("Registration check failed")
        # Fail safe: treat as NOT registered (forces /register)
        return False

def gate_wrapper(fn):
    """
    Wrap message/callback handlers so that in PRIVATE chats
    users must be registered first. If not registered, prompt /register.
    """
    async def _inner(update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        if _is_private(update):
            # If user is in registration flow, ignore any gated handler
            if context.user_data.get("registering"):
                return
            uid = _tg_uid(update)
            if uid and not is_registered(uid):
                # If it's a button press, show alert and also send a message
                if update.callback_query:
                    try:
                        await update.callback_query.answer("Please register first: tap /register", show_alert=True)
                    except Exception:
                        pass
                msg = (
                    f"Xush kelibsiz, {context.bot_data.get('BOT_TITLE', 'bot')}.\n"
                    "Davom etish uchun /register buyrug'i orqali ro'yxatdan o'ting."
                )
                if update.effective_message:
                    await update.effective_message.reply_text(msg)
                return
        return await fn(update, context, *args, **kwargs)
    return _inner
