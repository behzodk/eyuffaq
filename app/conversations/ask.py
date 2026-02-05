# app/conversations/ask.py

import html
import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.error import BadRequest
from telegram.ext import ContextTypes, MessageHandler, CallbackQueryHandler, filters

from ..supabase import sb_insert, sb_update, sb_select_sr
from ..config import MANAGERS_CHAT_ID
from ..utils import escape_name, gate_wrapper, is_registered
from execute import answer_question


async def handle_question(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return

    # If user is in registration flow, ignore AI answering.
    if context.user_data.get("registering"):
        return

    # Hard block until registered
    uid = update.effective_user.id if update.effective_user else None
    if not uid or not is_registered(uid):
        return

    if not MANAGERS_CHAT_ID:
        await update.message.reply_text("❌ The support channel is not configured. Please try later.")
        return

    qtext = (update.message.text or "").strip()
    if len(qtext.split()) < 3:
        await update.message.reply_text("Iltimos, savolingizni aniqroq va kamida 3 ta so'z bilan yozing.")
        return

    user = update.effective_user
    pending_msg = await update.message.reply_text("Bir daqiqa...")

    try:
        ai_answer = answer_question(qtext)
    except Exception:
        logging.exception("AI answer generation failed")
        ai_answer = (
            "Hozir avtomatik javobni ishlab chiqishda muammo bo'ldi. "
            "Savolingizni qo'llab-quvvatlash guruhiga yubordik, tez orada javob beramiz."
        )

    context.user_data["last_question"] = {
        "text": qtext,
        "ai_answer": ai_answer,
    }

    lower_ans = ai_answer.strip().lower()
    disallow_markers = [
        "jamg'armasi yoki uning dasturlari bilan bog'liq emas",
        "fondining rasmiy veb-saytida mavjud bo'lgan toifalarni ko'rib chiqishingiz",
    ]
    allow_escalate = not any(marker in lower_ans for marker in disallow_markers)

    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🙋 Javob yetarli emas", callback_data="ask:send")]]) if allow_escalate else None
    final_answer = ai_answer

    try:
        await pending_msg.edit_text(final_answer, reply_markup=kb)
    except Exception:
        await update.message.reply_text(final_answer, reply_markup=kb)


async def send_to_managers_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    data = context.user_data.get("last_question")
    if not data:
        await q.edit_message_text("Savol topilmadi. Iltimos, savolingizni qayta yuboring.")
        return

    user = update.effective_user
    qtext = data["text"]
    ai_answer = data["ai_answer"]

    user_details = {}
    try:
        user_rows = sb_select_sr(
            "app_users",
            {
                "select": "full_name,phone_number,current_university",
                "telegram_user_id": f"eq.{user.id}",
                "limit": 1
            }
        )
        if user_rows:
            user_details = user_rows[0]
    except Exception as e:
        logging.warning(f"Failed to fetch app_user details for manager ticket: {e}")

    full_name = html.escape(user_details.get("full_name", "N/A"))
    phone = html.escape(user_details.get("phone_number", "N/A"))
    uni = html.escape(user_details.get("current_university", "N/A"))

    sender = full_name if full_name != "N/A" else escape_name(user.first_name, user.last_name)
    userlink = f"<a href='tg://user?id={user.id}'>DM</a>"

    try:
        row = sb_insert("questions", {
            "user_id": user.id,
            "username": user.username or None,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "question": qtext,
            "group_id": None,
            "status": "open"
        })[0]
    except Exception:
        await q.edit_message_text("❌ Couldn’t create a ticket. Please try again later.")
        raise

    mgr_text = (
        f"🆕 New question — Ticket #{row['id']}\n\n"
        f"<b>From:</b> {sender} ({userlink})\n"
        f"<b>Phone:</b> {phone}\n"
        f"<b>University:</b> {uni}\n"
        f"<b>Question:</b>\n{html.escape(qtext)}\n\n"
        f"<b>AI draft:</b>\n{html.escape(ai_answer)}\n\n"
        f"➟ Reply to this message with the answer. The bot will forward it to the user."
    )

    try:
        sent = await update.get_bot().send_message(chat_id=MANAGERS_CHAT_ID, text=mgr_text, parse_mode="HTML")
        sb_update("questions", {"id": row["id"]}, {"manager_chat_message_id": sent.message_id, "status": "open"})
        await q.edit_message_text(f"{ai_answer}\n\n🟢 Savolingiz qo'llab-quvvatlash guruhiga yuborildi.")
    except BadRequest as e:
        logging.warning("Failed to deliver ticket to managers: %s", e)
        await q.edit_message_text(f"{ai_answer}\n\n⚠️ Savolingizni qo'llab-quvvatlash guruhiga yuborolmadik (chat topilmadi).")
    except Exception:
        logging.exception("Failed to deliver ticket to managers")
        await q.edit_message_text(f"{ai_answer}\n\n⚠️ Savolingizni qo'llab-quvvatlash guruhiga yuborishda xatolik yuz berdi.")


ask_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
    gate_wrapper(handle_question),
)

ask_send_handler = CallbackQueryHandler(gate_wrapper(send_to_managers_cb), pattern=r"^ask:send$")

__all__ = ["ask_handler", "ask_send_handler"]
