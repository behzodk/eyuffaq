import os
import json
import re
from typing import List
from functools import lru_cache
import html
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ConversationHandler, ContextTypes, filters
)
import requests
from dotenv import load_dotenv
from telegram import ReplyKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import BadRequest

# Load .env
load_dotenv()

# ---- ENV ----
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_ROLE = os.getenv("SUPABASE_SERVICE_ROLE")
BOT_TITLE = os.getenv("BOT_TITLE", "El-Yurt Umidi — FAQs")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
# Managers group (negative id for supergroups, e.g. -1001234567890)
MANAGERS_CHAT_ID = int(os.getenv("MANAGERS_CHAT_ID", "0") or "0")

if not TELEGRAM_BOT_TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
if not SUPABASE_URL or not SUPABASE_ANON_KEY:
    raise RuntimeError("SUPABASE_URL / SUPABASE_ANON_KEY missing")

print(f"Loaded ADMIN_IDS: {sorted(ADMIN_IDS)}")
print(f"MANAGERS_CHAT_ID: {MANAGERS_CHAT_ID or 'NOT SET'}")

HEADERS_READ = {
    "apikey": SUPABASE_ANON_KEY,
    "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
    "Accept": "application/json",
}
HEADERS_WRITE = {
    "apikey": SUPABASE_SERVICE_ROLE or "",
    "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE or ''}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}

# ---- Supabase helpers ----


def sb_select(path: str, params: dict) -> List[dict]:
    url = f"{SUPABASE_URL}/rest/v1/{path}"
    r = requests.get(url, headers=HEADERS_READ, params=params, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase SELECT {path} → {r.status_code}: {r.text}")
    return r.json()

def sb_select_sr(path: str, params: dict) -> List[dict]:
    url = f"{SUPABASE_URL}/rest/v1/{path}"
    r = requests.get(url, headers=HEADERS_WRITE, params=params, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase SELECT(SR) {path} → {r.status_code}: {r.text}")
    return r.json()

def sb_insert(table: str, payload: dict) -> List[dict]:
    if not SUPABASE_SERVICE_ROLE:
        raise RuntimeError("Missing SUPABASE_SERVICE_ROLE for writes")
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    r = requests.post(url, headers=HEADERS_WRITE, data=json.dumps(payload), timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase INSERT {table} → {r.status_code}: {r.text}")
    return r.json()

def sb_update(table: str, match: dict, payload: dict) -> List[dict]:
    if not SUPABASE_SERVICE_ROLE:
        raise RuntimeError("Missing SUPABASE_SERVICE_ROLE for writes")
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    params = {k: f"eq.{v}" for k, v in match.items()}
    r = requests.patch(url, headers=HEADERS_WRITE, params=params, data=json.dumps(payload), timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase UPDATE {table} → {r.status_code}: {r.text}")
    return r.json()

# ---- Caching ----
@lru_cache(maxsize=64)
def fetch_groups() -> List[dict]:
    return sb_select("faq_groups", {
        "select": 'id,name,slug,description,"order"',
        "order": "order.desc.nullslast"
    })

@lru_cache(maxsize=256)
def fetch_faqs_by_group(group_id: int) -> List[dict]:
    return sb_select("faqs", {
        "select": "id,question,answer,group_id",
        "group_id": f"eq.{group_id}",
        "is_active": "eq.true",
        "order": "created_at.asc"
    })

def clear_caches():
    fetch_groups.cache_clear()
    fetch_faqs_by_group.cache_clear()

# ---- UI builders ----
def group_keyboard(groups: List[dict], show_admin: bool) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(g["name"], callback_data=f"g:{g['id']}")] for g in groups]
    rows.append([InlineKeyboardButton("🙋 Ask a question", callback_data="ask:start")])
    if show_admin:
        rows.append([InlineKeyboardButton("🛠 Admin", callback_data="adm:panel")])
    return InlineKeyboardMarkup(rows)

def faq_list_keyboard(faqs: List[dict], group_id: int, page: int = 0, per_page: int = 10) -> InlineKeyboardMarkup:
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

# ---- Helpers ----

# ---- Reply Keyboard (persistent) ----
BROWSE_BTN = "📚 Browse categories"
ASK_BTN    = "🙋 Ask a question"
ADMIN_BTN  = "🛠 Admin"
HOME_BTN   = "🏠 Menu"

MENU_BUTTONS = {BROWSE_BTN, ASK_BTN, ADMIN_BTN, HOME_BTN}

MENU_REGEX = r'^(?:' + '|'.join(map(re.escape, MENU_BUTTONS)) + r')$'
MENU_FILTER = filters.TEXT & filters.Regex(MENU_REGEX)

async def escape_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Always show the persistent ReplyKeyboard + the categories InlineKeyboard
    await update.message.reply_text(
        "Main menu:",
        reply_markup=build_reply_keyboard(is_admin(update))
    )
    await update.message.reply_text(
        f"{BOT_TITLE}\nChoose a category:",
        reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
    )
    return ConversationHandler.END

def build_reply_keyboard(show_admin: bool) -> ReplyKeyboardMarkup:
    keyboard = [
        [BROWSE_BTN, ASK_BTN],
    ]
    if show_admin:
        keyboard.append([ADMIN_BTN])

    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        input_field_placeholder="Choose an action…"
    )

def slugify(txt: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (txt or "").strip().lower()).strip("-")
    return s or "group"

def is_admin(update: Update) -> bool:
    u = update.effective_user
    return bool(u and u.id in ADMIN_IDS)

def require_admin(update: Update) -> bool:
    if not is_admin(update):
        which = update.callback_query or update.message
        if which:
            which.reply_text("⛔️ Admins only.")
        return False
    return True

# ---- Public Handlers ----
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Main menu:",
        reply_markup=build_reply_keyboard(is_admin(update))
    )
    await update.message.reply_text(
        f"{BOT_TITLE}\nChoose a category:",
        reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Tap a category to browse FAQs, or press “Ask a question”.\n"
        "Commands:\n/start – open menu\n/help – this message\n/whoami – show your Telegram user id\n/admin – admin panel\n/chatid – show this chat id",
        reply_markup=build_reply_keyboard(is_admin(update))
    )


async def chatid_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Chat ID: {update.effective_chat.id}")

async def whoami_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    await update.message.reply_text(f"Your Telegram user id: {u.id}")

async def home_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        f"{BOT_TITLE}\nChoose a category:",
        reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
    )

async def group_cb(update: Update, context: ContextTypes.DEFAULT_TYPE, group_id: int, page: int = 0):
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
    await q.edit_message_text(
        f"{title}\nSelect a question:",
        reply_markup=faq_list_keyboard(faqs, group_id, page)
    )

async def question_cb(update: Update, context: ContextTypes.DEFAULT_TYPE, faq_id: int):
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

async def main_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()

    if txt in (BROWSE_BTN, HOME_BTN):
        await update.message.reply_text(
            "Main menu:",
            reply_markup=build_reply_keyboard(is_admin(update))
        )
        await update.message.reply_text(
            f"{BOT_TITLE}\nChoose a category:",
            reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
        )
        return

    if txt == ADMIN_BTN:
        return await admin_cmd(update, context)


async def callbacks_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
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

# ---- Admin Panel ----
async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update): return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Add Group", callback_data="adm:add_group")],
        [InlineKeyboardButton("➕ Add FAQ", callback_data="adm:add_faq")],
        [InlineKeyboardButton("🔄 Refresh Cache", callback_data="adm:refresh")]
    ])
    await update.message.reply_text("Admin panel:", reply_markup=kb)

async def admin_cb_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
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

# ---- Add Group Conversation ----
AG_NAME, AG_SLUG, AG_DESC = range(300, 303)

async def addgroup_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update): return ConversationHandler.END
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
        row = sb_insert("faq_groups", {
            "name": name, "slug": slug, "description": desc, "is_active": True
        })[0]
        clear_caches()
        await update.message.reply_text(
            f"✅ Group created:\n• id: {row['id']}\n• name: {row['name']}\n• slug: {row['slug']}"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Failed to create group: {e}")
    finally:
        context.user_data.pop("ag_name", None)
        context.user_data.pop("ag_slug", None)
    return ConversationHandler.END

# ---- Add FAQ Conversation ----
AF_GROUP, AF_QUESTION, AF_ANSWER = range(310, 313)

async def addfaq_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update): return ConversationHandler.END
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
        row = sb_insert("faqs", {
            "group_id": gid,
            "question": q,
            "answer": a,
            "is_active": True
        })[0]
        clear_caches()
        await update.message.reply_text(f"✅ FAQ created (id {row['id']}) under group {gid}.")
    except Exception as e:
        await update.message.reply_text(f"❌ Failed to create FAQ: {e}")
    finally:
        for k in ("af_group_id", "af_q"):
            context.user_data.pop(k, None)
    return ConversationHandler.END

# ---- Ask a question (user -> managers) ----
ASK_SELECT = 401
ASK_TEXT = 402

def ask_groups_keyboard(groups: List[dict]) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(g["name"], callback_data=f"ask:pick:{g['id']}")] for g in groups]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="ask:cancel")])
    return InlineKeyboardMarkup(rows)

async def ask_cancel_on_nav(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data

    # Show a quick toast either way
    await q.answer("Cancelled." if data == "ask:cancel" else None)

    if data == "ask:cancel":
        # Edit the inline message to show cancel confirmation + categories
        await q.edit_message_text(
            "❎ Cancelled. You’re back at the main menu:",
            reply_markup=group_keyboard(fetch_groups(), show_admin=is_admin(update))
        )
        # Also re-send the persistent ReplyKeyboard (can’t be set via edit)
        await q.message.reply_text(
            "Main menu:",
            reply_markup=build_reply_keyboard(is_admin(update))
        )
        return ConversationHandler.END

    # Forward normal navigation so UX continues
    if data == "home" or data.startswith(("g:", "p:", "q:")):
        await callbacks_router(update, context)

    return ConversationHandler.END

async def ask_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    groups = fetch_groups()
    kb = ask_groups_keyboard(groups)
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "Choose a category for your question:", reply_markup=kb
        )
    else:
        await update.message.reply_text(
            "Choose a category for your question:", reply_markup=kb
        )
    return ASK_SELECT

async def ask_pick_group_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    gid = int(q.data.split(":")[2])  # ask:pick:<id>
    context.user_data["ask_group_id"] = gid
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="ask:cancel")]])
    await q.edit_message_text("Please type your question. Our team will reply here.", reply_markup=kb)
    return ASK_TEXT

async def ask_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # --- NEW: let ReplyKeyboard buttons act as navigation even inside the convo
    txt = (update.message.text or "").strip()
    if txt in MENU_BUTTONS:
        # silently leave the ask flow and route the button press
        await main_menu_router(update, context)
        return ConversationHandler.END
    # --- END NEW

    if not MANAGERS_CHAT_ID:
        await update.message.reply_text("❌ The support channel is not configured. Please try later.")
        return ConversationHandler.END

    user = update.effective_user
    qtext = (update.message.text or "").strip()
    if len(qtext) < 5:
        await update.message.reply_text("Please provide a bit more detail so our team can help.")
        return ASK_TEXT

    gid = context.user_data.get("ask_group_id")

    try:
        row = sb_insert("questions", {
            "user_id": user.id,
            "username": user.username or None,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "question": qtext,
            "group_id": gid,
            "status": "open"
        })[0]
    except Exception:
        await update.message.reply_text("❌ Couldn’t create a ticket. Please try again later.")
        raise

    groups = {g["id"]: g["name"] for g in fetch_groups()}
    cat = groups.get(gid, "Uncategorized")
    sender = " ".join(filter(None, [user.first_name, user.last_name])) or "User"
    sender = html.escape(sender)
    userlink = f"<a href='tg://user?id={user.id}'>DM</a>"

    mgr_text = (
        f"🆕 New question — Ticket #{row['id']}\n"
        f"From: {sender} — {userlink}\n"
        f"Category: {html.escape(cat)}\n\n"
        f"{html.escape(qtext)}\n\n"
        f"➟ Reply to this message with the answer. The bot will forward it to the user."
    )
    sent = await update.get_bot().send_message(
        chat_id=MANAGERS_CHAT_ID, text=mgr_text, parse_mode="HTML"
    )

    sb_update("questions", {"id": row["id"]}, {"manager_chat_message_id": sent.message_id})
    await update.message.reply_text("✅ Got it! We sent your question to our team. You’ll receive the answer here.")
    context.user_data.pop("ask_group_id", None)
    return ConversationHandler.END


# ---- Managers' replies (group -> user) ----
async def manager_reply_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MANAGERS_CHAT_ID:
        return

    msg = update.message
    if not msg or not msg.reply_to_message:
        return

    # Support text OR caption (photo/document/video, etc.)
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
        await context.bot.send_message(chat_id=user_id, text=f"🟢 Answer from support:\n\n{answer_text}")
        sb_update("questions", {"id": ticket["id"]}, {"answer": answer_text, "status": "answered"})
        await msg.reply_text("✅ Sent to the user.")
    except BadRequest as e:
        await msg.reply_text(f"❌ Telegram error: {e}")
    except Exception as e:
        await msg.reply_text(f"❌ Failed to deliver to the user: {e}")

async def refresh_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_admin(update): return
    clear_caches()
    await update.message.reply_text("✅ Cache cleared.")

async def cancel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❎ Cancelled.")
    return ConversationHandler.END

# ---- Main ----
def main():
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    # Conversations FIRST (own adm:add_* and ask callbacks)
    addgroup_conv = ConversationHandler(
        entry_points=[
            CommandHandler("addgroup", addgroup_start),
            CallbackQueryHandler(addgroup_start, pattern=r"^adm:add_group$")
        ],
        states={
            AG_NAME: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, addgroup_name)
            ],
            AG_SLUG: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, addgroup_slug)
            ],
            AG_DESC: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, addgroup_desc)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_conv)],
        name="addgroup_conv",
        persistent=False,
    )
    app.add_handler(addgroup_conv, group=0)

    addfaq_conv = ConversationHandler(
        entry_points=[
            CommandHandler("addfaq", addfaq_start),
            CallbackQueryHandler(addfaq_start, pattern=r"^adm:add_faq$")
        ],
        states={
            AF_GROUP: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                CallbackQueryHandler(addfaq_pick_group_cb, pattern=r"^pickg:\d+$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, addfaq_group_text),
            ],
            AF_QUESTION: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, addfaq_question)
            ],
            AF_ANSWER: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, addfaq_answer)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_conv)],
        name="addfaq_conv",
        persistent=False,
    )
    app.add_handler(addfaq_conv, group=0)

    ask_conv = ConversationHandler(
        entry_points=[
            # ReplyKeyboard button as an entry point
            MessageHandler(filters.Regex(rf"^{re.escape(ASK_BTN)}$") & filters.ChatType.PRIVATE, ask_start),

            # Existing entry points
            CommandHandler("ask", ask_start, filters=filters.ChatType.PRIVATE),
            CallbackQueryHandler(ask_start, pattern=r"^ask:start$"),
        ],
        states={
            ASK_SELECT: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                CallbackQueryHandler(ask_pick_group_cb, pattern=r"^ask:pick:\d+$"),
                CallbackQueryHandler(ask_cancel_on_nav, pattern=r"^(ask:cancel|home|g:|p:|q:)"),
            ],
            ASK_TEXT: [
                MessageHandler(MENU_FILTER, escape_to_menu),
                CallbackQueryHandler(ask_cancel_on_nav, pattern=r"^(ask:cancel|home|g:|p:|q:)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, ask_text),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_conv)],
        name="ask_conv",
        persistent=False,
    )

    app.add_handler(ask_conv, group=0)

    # Admin callbacks (panel/refresh) before generic callbacks
    app.add_handler(CallbackQueryHandler(admin_cb_router, pattern=r"^adm:(panel|refresh)$"), group=1)

    # Public
    app.add_handler(CommandHandler("start", start,  filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("help", help_cmd, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("whoami", whoami_cmd, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("chatid", chatid_cmd, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("admin", admin_cmd, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("refresh", refresh_cmd, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(MessageHandler(
        (filters.TEXT & ~filters.COMMAND) & filters.ChatType.PRIVATE & ~filters.Regex(rf"^{re.escape(ASK_BTN)}$"),
        main_menu_router
    ), group=2)
    # Generic callback router for browse UI ONLY
    app.add_handler(CallbackQueryHandler(callbacks_router, pattern=r"^(home|g:|p:|q:)"), group=2)

    # Managers' replies in the support group
    if MANAGERS_CHAT_ID:
        app.add_handler(MessageHandler(filters.Chat(MANAGERS_CHAT_ID) & filters.REPLY & ~filters.COMMAND, manager_reply_handler), group=2)

    print("Bot is running…")
    app.run_polling()

if __name__ == "__main__":
    main()
