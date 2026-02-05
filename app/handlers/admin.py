# app/handlers/admin.py

from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes

from ..utils import require_admin
from ..cache import clear_caches


async def admin_cmd(update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update):
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Add Group", callback_data="adm:add_group")],
        [InlineKeyboardButton("➕ Add FAQ", callback_data="adm:add_faq")],
        [InlineKeyboardButton("🔄 Refresh Cache", callback_data="adm:refresh")]
    ])
    await update.message.reply_text("Admin panel:", reply_markup=kb)


async def admin_cb_router(update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    from ..utils import is_admin
    if not is_admin(update):
        return await q.message.reply_text("⛔️ Admins only.")
    data = q.data
    if data == "adm:panel":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Group", callback_data="adm:add_group")],
            [InlineKeyboardButton("➕ Add FAQ", callback_data="adm:add_faq")],
            [InlineKeyboardButton("🔄 Refresh Cache", callback_data="adm:refresh")]
        ])
        return await q.edit_message_text("Admin panel:", reply_markup=kb)
    if data == "adm:refresh":
        clear_caches()
        return await q.message.reply_text("✅ Cache cleared.")


async def refresh_cmd(update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update):
        return
    clear_caches()
    await update.message.reply_text("✅ Cache cleared.")