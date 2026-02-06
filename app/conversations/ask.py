# app/conversations/ask.py

import html
import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, MessageHandler, CallbackQueryHandler, filters

from ..config import MANAGERS_CHAT_ID
from ..utils import gate_wrapper, is_registered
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

    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("📩 Adminlarga yuborish", callback_data="ask:send")]]
    )

    try:
        await pending_msg.edit_text(ai_answer, reply_markup=kb)
    except Exception:
        await update.message.reply_text(ai_answer, reply_markup=kb)


async def send_to_admins_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if not MANAGERS_CHAT_ID:
        await q.edit_message_text("❌ Adminlar guruhi sozlanmagan. Keyinroq urinib ko'ring.")
        return

    data = context.user_data.get("last_question")
    if not data:
        await q.edit_message_text("Savol topilmadi. Iltimos, savolingizni qayta yuboring.")
        return

    user = update.effective_user
    qtext = data["text"]
    ai_answer = data["ai_answer"]

    sender = html.escape(" ".join(filter(None, [user.first_name, user.last_name])) or "User")
    userlink = f"<a href='tg://user?id={user.id}'>DM</a>"

    admin_text = (
        f"🆕 New AI question\n\n"
        f"<b>From:</b> {sender} ({userlink})\n"
        f"<b>Question:</b>\n{html.escape(qtext)}\n\n"
        f"<b>AI answer:</b>\n{html.escape(ai_answer)}\n\n"
        f"➟ Reply in this chat if you want to follow up."
    )

    try:
        await update.get_bot().send_message(
            chat_id=MANAGERS_CHAT_ID, text=admin_text, parse_mode="HTML"
        )
        await q.edit_message_text(f"{ai_answer}\n\n✅ Savolingiz adminlarga yuborildi.")
    except Exception:
        logging.exception("Failed to forward to admins")
        await q.edit_message_text(f"{ai_answer}\n\n⚠️ Adminlarga yuborishda xatolik yuz berdi.")


ask_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
    gate_wrapper(handle_question),
)

ask_send_handler = CallbackQueryHandler(gate_wrapper(send_to_admins_cb), pattern=r"^ask:send$")

__all__ = ["ask_handler", "ask_send_handler"]
