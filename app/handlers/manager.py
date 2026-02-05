# app/handlers/manager.py

from telegram.ext import ContextTypes
from telegram.error import BadRequest

from ..supabase import sb_select_sr, sb_update
from ..config import MANAGERS_CHAT_ID


async def manager_reply_handler(update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MANAGERS_CHAT_ID:
        return
    msg = update.message
    if not msg or not msg.reply_to_message:
        return

    answer_text = (msg.text or msg.caption or "").strip()
    if not answer_text:
        await msg.reply_text("❌ Please add text (or a caption) with your answer.")
        return

    replied_id = msg.reply_to_message.message_id

    rows = sb_select_sr("questions", {
        "select": "id,user_id,status",
        "manager_chat_message_id": f"eq.{replied_id}"
    })
    if not rows:
        await msg.reply_text("❓ I couldn't match this reply to a ticket. Please reply to the bot’s ticket message (the one the bot posted).")
        return

    ticket = rows[0]
    user_id = ticket["user_id"]

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"🟢 Answer from support:\n\n{answer_text}",
        )
        sb_update("questions", {"id": ticket["id"]}, {"answer": answer_text, "status": "answered"})
        await msg.reply_text("✅ Sent to the user.")
    except BadRequest as e:
        await msg.reply_text(f"❌ Telegram error: {e}")
    except Exception as e:
        await msg.reply_text(f"❌ Failed to deliver to the user: {e}")
