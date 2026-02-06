# app/handlers/public.py

from telegram import Update
from telegram.ext import ContextTypes
from ..cache import clear_caches


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_caches()
    await update.message.reply_text(
        "Men EYUF AI yordamchisiman. Savolingizni yuboring, darhol javob beraman."
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Savolingizni botga yozing. AI yordamchi javob beradi."
    )


async def chatid_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Chat ID: {update.effective_chat.id}")


async def whoami_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    await update.message.reply_text(f"Your Telegram user id: {u.id}")
