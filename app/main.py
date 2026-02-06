# app/main.py
import asyncio
import logging
import signal

from telegram.ext import Application, CommandHandler, ContextTypes, filters
from .config import TELEGRAM_BOT_TOKEN, BOT_TITLE
from .utils import gate_wrapper, is_registered, _tg_uid
from .handlers import start, help_cmd, whoami_cmd, chatid_cmd
from .conversations import ask_handler, ask_send_handler, registration_handlers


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

    # Public (all private commands are gated except /start which uses start_gate)
    app.add_handler(CommandHandler("start", start_gate, filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("help",  gate_wrapper(help_cmd),   filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("whoami", gate_wrapper(whoami_cmd), filters=filters.ChatType.PRIVATE), group=2)
    app.add_handler(CommandHandler("chatid", gate_wrapper(chatid_cmd), filters=filters.ChatType.PRIVATE), group=2)

    # Generic text -> AI answer (private chats only)
    app.add_handler(ask_handler, group=3)
    app.add_handler(ask_send_handler, group=3)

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
