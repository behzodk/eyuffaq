# app/ui.py

import re
from telegram import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup
from .cache import fetch_groups

# Reply Keyboard labels
BROWSE_BTN = "📚 Browse categories"
ASK_BTN    = "🙋 Ask a question"
ADMIN_BTN  = "🛠 Admin"
HOME_BTN   = "🏠 Menu"

MENU_BUTTONS = {BROWSE_BTN, ASK_BTN, ADMIN_BTN, HOME_BTN}
MENU_REGEX = r'^(?:' + '|'.join(map(re.escape, MENU_BUTTONS)) + r')$'


def group_keyboard(groups, show_admin: bool) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(g["name"], callback_data=f"g:{g['id']}")] for g in groups]
    if show_admin:
        rows.append([InlineKeyboardButton("🛠 Admin", callback_data="adm:panel")])
    return InlineKeyboardMarkup(rows)


def faq_list_keyboard(faqs, group_id: int, page: int = 0, per_page: int = 10) -> InlineKeyboardMarkup:
    start = page * per_page
    items = faqs[start:start+per_page]
    rows = [[InlineKeyboardButton(
        f"• {f['question'][:48]}{'…' if len(f['question'])>48 else ''}",
        callback_data=f"q:{f['id']}"
    )] for f in items]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"p:{group_id}:{page-1}"))
    if start + per_page < len(faqs):
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"p:{group_id}:{page+1}"))
    rows.append(nav if nav else [InlineKeyboardButton("↩️ Back to groups", callback_data="home")])
    if nav:
        rows.append([InlineKeyboardButton("↩️ Groups", callback_data="home")])
    rows.append([InlineKeyboardButton("🙋 Ask a question", callback_data="ask:start")])
    return InlineKeyboardMarkup(rows)


def ask_groups_keyboard(groups):
    rows = [[InlineKeyboardButton(g["name"], callback_data=f"ask:pick:{g['id']}")] for g in groups]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="ask:cancel")])
    return InlineKeyboardMarkup(rows)


def build_reply_keyboard(show_admin: bool) -> ReplyKeyboardMarkup:
    if not show_admin:
        return None
    keyboard = [[BROWSE_BTN], [ADMIN_BTN]]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, input_field_placeholder="Yuborish uchun matn yozing…")
