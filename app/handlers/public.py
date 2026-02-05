# app/handlers/public.py

from telegram import Update, ReplyKeyboardRemove
from telegram.ext import ContextTypes

from ..ui import build_reply_keyboard, group_keyboard, BROWSE_BTN, HOME_BTN, ADMIN_BTN
from ..utils import is_admin
from ..cache import fetch_groups, clear_caches
from ..handlers.admin import admin_cmd


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_caches()
    if is_admin(update):
        await update.message.reply_text("Main menu:", reply_markup=build_reply_keyboard(True))
        await update.message.reply_text(
            f"{context.bot_data.get('BOT_TITLE')}",
            reply_markup=group_keyboard(fetch_groups(), show_admin=True),
        )
        return

    await update.message.reply_text(
        "Men EYUF AI yordamchisiman. Savolingizni yuboring, darhol javob beraman.",
        reply_markup=ReplyKeyboardRemove(),
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_admin(update):
        await update.message.reply_text(
            "Tap a category to browse FAQs, or press “Ask a question”.\n"
            "Commands:\n/start – open menu\n/help – this message\n/whoami – show your Telegram user id\n/admin – admin panel\n/chatid – show this chat id",
            reply_markup=build_reply_keyboard(True),
        )
        return

    await update.message.reply_text(
        "Savolingizni botga yozing. AI yordamchi javob beradi va savolingizni qo'llab-quvvatlash guruhiga yuboradi.",
    )


async def chatid_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Chat ID: {update.effective_chat.id}")


async def whoami_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    await update.message.reply_text(f"Your Telegram user id: {u.id}")


async def main_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()
    admin_user = is_admin(update)

    if admin_user and txt in (BROWSE_BTN, HOME_BTN):
        await update.message.reply_text("Main menu:", reply_markup=build_reply_keyboard(is_admin(update)))
        from ..cache import fetch_groups
        from ..ui import group_keyboard
        await update.message.reply_text(
            f"{context.bot_data.get('BOT_TITLE')}",
            reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
        )
        return
    if admin_user and txt == ADMIN_BTN:
        return await admin_cmd(update, context)

    await update.message.reply_text(
        "Savolingizni yuboring — AI yordamchi javob beradi va savolingizni qo'llab-quvvatlash guruhiga uzatadi."
    )
