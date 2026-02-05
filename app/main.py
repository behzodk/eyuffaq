# app/main.py
import asyncio
import logging
import re
import signal
import requests

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from .config import TELEGRAM_BOT_TOKEN, BOT_TITLE, MANAGERS_CHAT_ID, SUPABASE_URL, SUPABASE_SERVICE_ROLE
from .utils import gate_wrapper, is_registered, _tg_uid
from .ui import MENU_REGEX
from .handlers import (
    start, help_cmd, whoami_cmd, chatid_cmd, main_menu_router,
    admin_cmd, admin_cb_router, refresh_cmd,
    callbacks_router, manager_reply_handler,
)
from .conversations import addgroup_conv, addfaq_conv, ask_handler, ask_send_handler, registration_handlers


logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# ---------- Registration gate helpers ----------
# (These functions were moved to app/utils.py)
# ---------------------------------------------

async def start_gate(update, context: ContextTypes.DEFAULT_TYPE):
    """
    Start command with registration requirement:
    - If registered -> route to original /start
    - If not -> prompt to /register (do not open menus)
    """
    uid = _tg_uid(update)
    if uid and is_registered(uid):
        return await start(update, context)
    await update.message.reply_text(
        f"Xush kelibsiz, {context.bot_data.get('BOT_TITLE', 'bot')}!\n"
        "Javoblar sifatini oshirish uchun qisqa ro'yxatdan o'ting: /register"
    )


# ---------- Application wiring ----------

def build_app() -> Application:
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    # Make BOT_TITLE accessible inside handlers via context.bot_data
    app.bot_data["BOT_TITLE"] = BOT_TITLE

    # Conversations FIRST (registration first so it can catch /register)
    # registration_handlers may be a function or an instance; support both:
    reg_handler = registration_handlers() if callable(registration_handlers) else registration_handlers
    app.add_handler(reg_handler, group=0)

    app.add_handler(addgroup_conv, group=0)
    app.add_handler(addfaq_conv, group=0)

    # Admin callbacks (panel/refresh) — gated — before generic callbacks
    app.add_handler(
        CallbackQueryHandler(gate_wrapper(admin_cb_router), pattern=r"^adm:(panel|refresh)$"),
        group=1,
    )

    # Public (all private commands are gated except /start which uses start_gate)
    app.add_handler(CommandHandler("start", start_gate, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("help",  gate_wrapper(help_cmd),   filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("whoami", gate_wrapper(whoami_cmd), filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("chatid", gate_wrapper(chatid_cmd), filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("admin", gate_wrapper(admin_cmd),   filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("refresh", gate_wrapper(refresh_cmd), filters=filters.ChatType.PRIVATE), group=2)

    # Main menu router for reply-keyboard (handles known MENU_REGEX buttons) — gated
    app.add_handler(
        MessageHandler(
            filters.TEXT
            & ~filters.COMMAND
            & filters.ChatType.PRIVATE
            & filters.Regex(re.compile(MENU_REGEX)),
            gate_wrapper(main_menu_router),
        ),
        group=2,
    )

    # Generic callback router for browse UI ONLY — gated
    app.add_handler(CallbackQueryHandler(gate_wrapper(callbacks_router), pattern=r"^(home|g:|p:|q:)"), group=2)

    # Generic text -> AI answer; optional escalate to managers
    app.add_handler(ask_handler, group=3)
    app.add_handler(ask_send_handler, group=3)

    # Managers' replies in the support group (do NOT gate group chat)
    if MANAGERS_CHAT_ID:
        app.add_handler(
            MessageHandler(
                filters.Chat(MANAGERS_CHAT_ID) & filters.REPLY & ~filters.COMMAND,
                manager_reply_handler,
            ),
            group=2,
        )

    return app


async def main_async() -> None:
    app = build_app()
    print("Bot is starting…")

    # Bring the bot up explicitly (Python 3.14 friendly)
    await app.initialize()
    await app.start()
    await app.updater.start_polling()

    # Wait until a stop signal is received (replacement for Updater.idle())
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            # Fallback on platforms that don't support signal handlers in the event loop
            pass

    try:
        await stop_event.wait()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        # Graceful shutdown order: stop polling -> stop app -> shutdown
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        print("Bot stopped.")


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
