# app/conversations/add_group.py

from telegram.ext import ConversationHandler, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters
from telegram import Update
from ..utils import require_admin, slugify
from ..ui import build_reply_keyboard
from ..cache import clear_caches
from ..supabase import sb_insert

AG_NAME, AG_SLUG, AG_DESC = range(300, 303)


async def addgroup_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update):
        return ConversationHandler.END
    if update.callback_query:
        await update.callback_query.edit_message_text("🗂 Send group name (required):")
    else:
        await update.message.reply_text("🗂 Send group name (required):")
    return AG_NAME


async def addgroup_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["ag_name"] = update.message.text.strip()
    await update.message.reply_text("Slug (optional). Send `-` to auto-generate.", parse_mode="Markdown")
    return AG_SLUG


async def addgroup_slug(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    context.user_data["ag_slug"] = None if txt == "-" else slugify(txt)
    await update.message.reply_text("Short description (optional). Send `-` to skip.", parse_mode="Markdown")
    return AG_DESC


async def addgroup_desc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = context.user_data.get("ag_name")
    slug = context.user_data.get("ag_slug") or slugify(name)
    desc = None if update.message.text.strip() == "-" else update.message.text.strip()
    try:
        row = sb_insert(
            "faq_groups",
            {
                "name": name,
                "slug": slug,
                "description": desc,
                "is_active": True,
                "tg_user_id": update.effective_user.id,
            },
        )[0]
        clear_caches()
        await update.message.reply_text(f"✅ Group created:\n• id: {row['id']}\n• name: {row['name']}\n• slug: {row['slug']}")
    except Exception as e:
        await update.message.reply_text(f"❌ Failed to create group: {e}")
    finally:
        context.user_data.pop("ag_name", None)
        context.user_data.pop("ag_slug", None)
    return ConversationHandler.END


addgroup_conv = ConversationHandler(
    entry_points=[
        CommandHandler("addgroup", addgroup_start),
        CallbackQueryHandler(addgroup_start, pattern=r"^adm:add_group$")
    ],
    states={
        AG_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, addgroup_name)],
        AG_SLUG: [MessageHandler(filters.TEXT & ~filters.COMMAND, addgroup_slug)],
        AG_DESC: [MessageHandler(filters.TEXT & ~filters.COMMAND, addgroup_desc)],
    },
    fallbacks=[],
    name="addgroup_conv",
    persistent=False,
    per_message=True,
)
