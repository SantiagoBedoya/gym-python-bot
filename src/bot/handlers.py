"""
Telegram bot handlers. All handlers are async; blocking agent calls are
offloaded to a thread pool via asyncio.to_thread.
"""

import asyncio
import logging

from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.config import settings

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ handlers


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    await update.message.reply_text(
        f"¡Hola {tg_user.first_name}! Soy GymBot 💪\n\n"
        "Puedo ayudarte a registrar tus entrenamientos, crear rutinas y ver tu progreso.\n\n"
        "Solo cuéntame lo que hiciste o lo que quieres hacer. Por ejemplo:\n"
        '• "Empieza una sesión de entrenamiento"\n'
        '• "Hice 4 series de press banca: 8 reps con 80 kg"\n'
        '• "Crea una rutina de empuje"\n'
        '• "Muéstrame mi historial"\n\n'
        "Usa /help para ver todos los comandos."
    )


async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Comandos disponibles:\n\n"
        "/start — Iniciar el bot\n"
        "/help — Mostrar esta ayuda\n"
        "/clear — Limpiar conversación actual\n\n"
        "También puedes hablarme en lenguaje natural:\n"
        '• "Inicia entrenamiento"\n'
        '• "Registra 3x10 de sentadillas con 100 kg"\n'
        '• "Termina la sesión"\n'
        '• "Crea una rutina llamada Pierna con: sentadilla 4x8, prensa 3x12"\n'
        '• "Muéstrame mis rutinas"\n'
        '• "¿Cómo he progresado en press banca?"'
    )


async def clear_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.agent.agent import clear_thread_messages

    clear_thread_messages()
    await update.message.reply_text("Conversación limpiada 💣\n\nAhora we'll start fresh.")


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_text = update.message.text

    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action=ChatAction.TYPING
    )

    try:
        from src.agent.agent import run_agent

        response = await asyncio.to_thread(run_agent, user_text)
    except Exception as exc:
        logger.exception("Agent error: %s", exc)
        response = f"Ocurrió un error al procesar tu mensaje. Por favor intenta de nuevo.\n\nDetalle: {exc}"

    await update.message.reply_text(response, parse_mode=ParseMode.HTML)


# ------------------------------------------------------------------ app factory


def build_application() -> Application:
    app = Application.builder().token(settings.telegram_bot_token).build()
    app.add_handler(CommandHandler("start", start_handler))
    app.add_handler(CommandHandler("help", help_handler))
    app.add_handler(CommandHandler("clear", clear_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    return app
