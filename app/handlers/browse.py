# app/handlers/browse.py

from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes

from ..cache import fetch_groups, fetch_faqs_by_group
from ..ui import group_keyboard, faq_list_keyboard
from ..utils import is_admin
from ..supabase import sb_select


async def home_cb(update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        f"{context.bot_data.get('BOT_TITLE')}\nChoose a category:",
        reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
    )


async def group_cb(update, context: ContextTypes.DEFAULT_TYPE, group_id: int, page: int = 0):
    q = update.callback_query
    await q.answer()
    faqs = fetch_faqs_by_group(group_id)
    title = next((g['name'] for g in fetch_groups() if g['id'] == group_id), 'FAQs')
    if not faqs:
        await q.edit_message_text(
            f"{title}\nNo FAQs in this category yet.",
            reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
        )
        return
    await q.edit_message_text(f"{title}\nSelect a question:", reply_markup=faq_list_keyboard(faqs, group_id, page))


async def question_cb(update, context: ContextTypes.DEFAULT_TYPE, faq_id: int):
    q = update.callback_query
    await q.answer()
    data = sb_select("faqs", {"select": "id,question,answer", "id": f"eq.{faq_id}"})
    if not data:
        await q.edit_message_text(
            "This FAQ was removed.",
            reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
        )
        return
    item = data[0]
    text = f"<b>{item['question']}</b>\n\n{item['answer']}"
    await q.edit_message_text(
        text, parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("↩️ Back", callback_data="home")],
            [InlineKeyboardButton("🙋 Still need help? Ask", callback_data="ask:start")]
        ])
    )


async def callbacks_router(update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
    if not is_admin(update):
        await q.answer("Admins only.")
        return
    if data == "home":
        return await home_cb(update, context)
    if data.startswith("g:"):
        gid = int(data.split(":")[1])
        return await group_cb(update, context, gid)
    if data.startswith("p:"):
        _, gid, page = data.split(":")
        gid, page = int(gid), int(page)
        return await group_cb(update, context, gid, page)
    if data.startswith("q:"):
        fid = int(data.split(":")[1])
        return await question_cb(update, context, fid)
