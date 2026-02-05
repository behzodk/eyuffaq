# app/conversations/add_faq.py

from telegram.ext import ConversationHandler, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from ..cache import fetch_groups, clear_caches
from ..supabase import sb_insert
from ..utils import gate_wrapper, require_admin

AF_GROUP, AF_QUESTION, AF_ANSWER = range(310, 313)


async def addfaq_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update):
        return ConversationHandler.END
        
    groups = fetch_groups()
    if not groups:
        await (update.callback_query or update.message).reply_text("No groups yet. Create one with /addgroup.")
        return ConversationHandler.END
    lines = [f"{g['id']}: {g['name']}" for g in groups]
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(g["name"], callback_data=f"pickg:{g['id']}")] for g in groups])
    if update.callback_query:
        await update.callback_query.edit_message_text(
            "Choose a group (or send the group ID):\n\n" + "\n".join(lines), reply_markup=kb
        )
    else:
        await update.message.reply_text(
            "Choose a group (or send the group ID):\n\n" + "\n".join(lines), reply_markup=kb
        )
    return AF_GROUP


async def addfaq_pick_group_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    gid = int(q.data.split(":")[1])
    context.user_data["af_group_id"] = gid
    await q.edit_message_text("Send the *question*:", parse_mode="Markdown")
    return AF_QUESTION


async def addfaq_group_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        gid = int(update.message.text.strip())
    except ValueError:
        return await update.message.reply_text("Send a valid numeric group ID or tap a button.")
    context.user_data["af_group_id"] = gid
    await update.message.reply_text("Send the *question*:", parse_mode="Markdown")
    return AF_QUESTION


async def addfaq_question(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["af_q"] = update.message.text.strip()
    await update.message.reply_text("Send the *answer*:", parse_mode="Markdown")
    return AF_ANSWER


async def addfaq_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    gid = context.user_data.get("af_group_id")
    q = context.user_data.get("af_q")
    a = update.message.text.strip()
    try:
        row = sb_insert(
            "faqs",
            {
                "group_id": gid,
                "question": q,
                "answer": a,
                "is_active": True,
                "tg_user_id": update.effective_user.id,
            },
        )[0]
        clear_caches()
        await update.message.reply_text(f"✅ FAQ created (id {row['id']}) under group {gid}.")
    except Exception as e:
        await update.message.reply_text(f"❌ Failed to create FAQ: {e}")
    finally:
        for k in ("af_group_id", "af_q"):
            context.user_data.pop(k, None)
    return ConversationHandler.END


addfaq_conv = ConversationHandler(
    entry_points=[
        CommandHandler("addfaq", gate_wrapper(addfaq_start)),
        CallbackQueryHandler(gate_wrapper(addfaq_start), pattern=r"^adm:add_faq$")
    ],
    states={
        AF_GROUP: [
            CallbackQueryHandler(addfaq_pick_group_cb, pattern=r"^pickg:\d+$"),
            MessageHandler(filters.TEXT & ~filters.COMMAND, addfaq_group_text),
        ],
        AF_QUESTION: [MessageHandler(filters.TEXT & ~filters.COMMAND, addfaq_question)],
        AF_ANSWER: [MessageHandler(filters.TEXT & ~filters.COMMAND, addfaq_answer)],
    },
    fallbacks=[],
    name="addfaq_conv",
    persistent=False,
    per_message=True,
)
