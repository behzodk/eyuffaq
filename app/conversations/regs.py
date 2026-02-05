# app/conversations/regs.py
import re
import requests
from telegram import Update, KeyboardButton, ReplyKeyboardMarkup
from telegram.ext import (
    ConversationHandler, CommandHandler, MessageHandler, ContextTypes, filters
)
from ..config import SUPABASE_URL, SUPABASE_SERVICE_ROLE, BOT_TITLE

NAME, PHONE, UNI = range(3)

def _sb_headers():
    return {
        "apikey": SUPABASE_SERVICE_ROLE,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE}",
    }

def is_registered(telegram_user_id: int) -> bool:
    try:
        r = requests.get(
            f"{SUPABASE_URL}/rest/v1/app_users",
            params={"select": "id", "telegram_user_id": f"eq.{telegram_user_id}", "limit": 1},
            headers=_sb_headers(),
            timeout=6,
        )
        r.raise_for_status()
        return bool(r.json())
    except Exception:
        return False

def normalize_phone(raw: str) -> str | None:
    # Allow any E.164-looking number. Strip common separators, support + or 00 prefix.
    s = re.sub(r"[^\d+]", "", (raw or "").strip())

    # Convert 00 prefix to +
    if s.startswith("00"):
        s = "+" + s[2:]

    # With +
    if s.startswith("+"):
        digits = s[1:]
        if digits.isdigit() and 7 <= len(digits) <= 15:
            return "+" + digits
        return None

    # Digits only, still accept and normalize to +
    if s.isdigit() and 7 <= len(s) <= 15:
        return "+" + s

    return None

async def register_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if is_registered(uid):
        await update.message.reply_text("Siz allaqachon ro'yxatdan o'tgansiz.")
        return ConversationHandler.END

    context.user_data["registering"] = True
    await update.message.reply_text(
        f"Assalomu alaykum! Javoblarning sifatini oshirish uchun qisqa ro'yxatdan o'tish lozim. "
        "Ma'lumotlaringiz shaxsga doir ma'lumotlar to'g'risidagi qonunchilikka muvofiq saqlanadi va uchinchi shaxslar bilan ulashilmaydi. "
        "To'liq ismingizni yuboring."
    )
    return NAME

async def got_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if len(name) < 2:
        await update.message.reply_text("Iltimos, to'liq ismingizni yuboring.")
        return NAME
    context.user_data["full_name"] = name

    kb = [[KeyboardButton("Share phone number", request_contact=True)]]
    await update.message.reply_text(
        "Telefon raqamingizni yuboring (tugmani bosing yoki +998997771122 ko'rinishida yozing).",
        reply_markup=ReplyKeyboardMarkup(kb, one_time_keyboard=True, resize_keyboard=True),
    )
    return PHONE

async def got_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = None
    if update.message.contact and update.message.contact.phone_number:
        raw = update.message.contact.phone_number
    elif update.message.text:
        raw = update.message.text

    phone = normalize_phone(raw or "")
    if not phone:
        await update.message.reply_text("Raqam noto'g'ri ko'rinishda. Qayta yuboring (masalan, +998997771122).")
        return PHONE

    context.user_data["phone_number"] = phone
    await update.message.reply_text("Hozirgi o'quv muassasangiz nomini yozing (agar hali yo'q bo'lsa, \"-\" deb yuboring).")
    return UNI

async def got_uni(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uni = (update.message.text or "").strip()
    if uni == "-":
        uni_val = "-"
    elif len(uni) < 2:
        await update.message.reply_text("Iltimos, o'quv muassasasi nomini yozing yoki \"-\" deb yuboring.")
        return UNI
    else:
        uni_val = uni

    uid = update.effective_user.id
    payload = {
        "telegram_user_id": uid,
        "full_name": context.user_data.get("full_name"),
        "phone_number": context.user_data.get("phone_number"),
        "current_university": uni_val,
    }

    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/app_users",
            json=payload,
            headers={**_sb_headers(), "Content-Type": "application/json", "Prefer": "return=representation"},
            timeout=8,
        )
        if r.status_code in (200, 201):
            await update.message.reply_text("✅ Ro'yxatdan o'tdingiz. Endi /start buyrug'i bilan botdan foydalanishni boshlang.", reply_markup=ReplyKeyboardMarkup([["/start"]], one_time_keyboard=True, resize_keyboard=True))
        elif r.status_code == 409:
            await update.message.reply_text("Siz allaqachon ro'yxatdan o'tgansiz.")
        else:
            await update.message.reply_text(f"Ro'yxatdan o'tkazib bo'lmadi (HTTP {r.status_code}). Keyinroq urinib ko'ring.")
    except Exception:
        await update.message.reply_text("Ro'yxatdan o'tkazishda tarmoq xatosi. Keyinroq urinib ko'ring.")
    finally:
        context.user_data.pop("registering", None)
        context.user_data.clear()

    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("registering", None)
    context.user_data.clear()
    await update.message.reply_text("Ro'yxatdan o'tish bekor qilindi.")
    return ConversationHandler.END

registration_handlers = ConversationHandler(
    entry_points=[CommandHandler("register", register_cmd, filters=filters.ChatType.PRIVATE)],
    states={
        NAME:  [MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, got_name)],
        PHONE: [
            MessageHandler(filters.ChatType.PRIVATE & filters.CONTACT, got_phone),
            MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, got_phone),
        ],
        UNI:   [MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, got_uni)],
    },
    fallbacks=[CommandHandler("cancel", cancel, filters=filters.ChatType.PRIVATE)],
    allow_reentry=True,
)
