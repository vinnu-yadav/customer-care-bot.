"""
Telegram Bot with Firebase Login System
-----------------------------------------
Commands:
  /start   - Welcome message + menu buttons
  /login   - Start login flow (asks for special code)
  /logout  - Unlink telegram account from user account
  /myinfo  - Show logged-in user's info (from Firebase)
  /help    - List available commands
  /about   - About this bot

Buttons (inline keyboard) mirror the commands so users can tap
instead of typing.

Requires:
  pip install python-telegram-bot==21.* firebase-admin python-dotenv

Firestore collections expected:
  users
    <doc_id>
      name: str
      email: str
      phone: str
      telegram_id: int (set after login)
      ...any other profile fields you want /myinfo to show

  login_codes
    <doc_id>
      code: str          e.g. "ABC123"
      user_id: str        -> matches a document ID in "users"
      used: bool
      created_at: timestamp (optional, for expiry logic)
"""

import logging
import os

from dotenv import load_dotenv

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardRemove,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

import firebase_admin
from firebase_admin import credentials, firestore

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
FIREBASE_CREDENTIALS_PATH = os.getenv("FIREBASE_CREDENTIALS_PATH", "serviceAccountKey.json")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN not set. Put it in a .env file or your environment.")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Firebase init
cred = credentials.Certificate(FIREBASE_CREDENTIALS_PATH)
firebase_admin.initialize_app(cred)
db = firestore.client()

USERS_COLLECTION = "users"
LOGIN_CODES_COLLECTION = "login_codes"

# Conversation state for /login
WAITING_FOR_CODE = 1


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_user_doc_by_telegram_id(telegram_id: int):
    """Return (doc_ref, doc_dict) for the users doc linked to this telegram id, or (None, None)."""
    query = db.collection(USERS_COLLECTION).where("telegram_id", "==", telegram_id).limit(1).stream()
    doc = next(query, None)
    if doc is None:
        return None, None
    return doc.reference, doc.to_dict()


def main_menu_keyboard(is_logged_in: bool) -> InlineKeyboardMarkup:
    if is_logged_in:
        rows = [
            [InlineKeyboardButton("👤 My Info", callback_data="myinfo")],
            [InlineKeyboardButton("🚪 Logout", callback_data="logout")],
            [InlineKeyboardButton("ℹ️ About", callback_data="about"),
             InlineKeyboardButton("❓ Help", callback_data="help")],
        ]
    else:
        rows = [
            [InlineKeyboardButton("🔑 Login", callback_data="login")],
            [InlineKeyboardButton("ℹ️ About", callback_data="about"),
             InlineKeyboardButton("❓ Help", callback_data="help")],
        ]
    return InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_id = update.effective_user.id
    _, user_data = get_user_doc_by_telegram_id(telegram_id)
    logged_in = user_data is not None

    name = user_data.get("name") if logged_in else update.effective_user.first_name
    text = (
        f"👋 Welcome, {name}!\n\n"
        + ("You're logged in. Use the menu below." if logged_in
           else "You're not logged in yet. Tap Login and send your special code.")
    )
    await update.message.reply_text(text, reply_markup=main_menu_keyboard(logged_in))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "*Available commands:*\n"
        "/start - Show main menu\n"
        "/login - Log in with your special code\n"
        "/logout - Unlink your account\n"
        "/myinfo - Show your info (requires login)\n"
        "/help - Show this message\n"
        "/about - About this bot"
    )
    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode="Markdown")
    else:
        await update.message.reply_text(text, parse_mode="Markdown")


async def about_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = "This bot links your Telegram account to your database profile via Firebase."
    if update.callback_query:
        await update.callback_query.edit_message_text(text)
    else:
        await update.message.reply_text(text)


async def myinfo_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_id = update.effective_user.id
    _, user_data = get_user_doc_by_telegram_id(telegram_id)

    if not user_data:
        text = "You're not logged in. Use /login <code> first."
    else:
        lines = ["*Your Info:*"]
        for key, value in user_data.items():
            if key == "telegram_id":
                continue
            lines.append(f"*{key.capitalize()}:* {value}")
        text = "\n".join(lines)

    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode="Markdown")
    else:
        await update.message.reply_text(text, parse_mode="Markdown")


async def logout_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_id = update.effective_user.id
    doc_ref, user_data = get_user_doc_by_telegram_id(telegram_id)

    if not user_data:
        text = "You're not logged in."
    else:
        doc_ref.update({"telegram_id": firestore.DELETE_FIELD})
        text = "You've been logged out."

    if update.callback_query:
        await update.callback_query.edit_message_text(text)
    else:
        await update.message.reply_text(text)


# ---------------------------------------------------------------------------
# Login conversation (multi-step: /login -> user sends code -> verify)
# ---------------------------------------------------------------------------

async def login_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_id = update.effective_user.id
    _, user_data = get_user_doc_by_telegram_id(telegram_id)

    if user_data:
        text = "You're already logged in."
        if update.callback_query:
            await update.callback_query.edit_message_text(text)
        else:
            await update.message.reply_text(text)
        return ConversationHandler.END

    text = "Please send your special login code now (or /cancel to stop)."
    if update.callback_query:
        await update.callback_query.edit_message_text(text)
    else:
        await update.message.reply_text(text, reply_markup=ReplyKeyboardRemove())
    return WAITING_FOR_CODE


async def login_receive_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = update.message.text.strip()
    telegram_id = update.effective_user.id

    query = (
        db.collection(LOGIN_CODES_COLLECTION)
        .where("code", "==", code)
        .where("used", "==", False)
        .limit(1)
        .stream()
    )
    code_doc = next(query, None)

    if not code_doc:
        await update.message.reply_text("❌ Invalid or already-used code. Try again or /cancel.")
        return WAITING_FOR_CODE

    code_data = code_doc.to_dict()
    user_id = code_data.get("user_id")
    user_ref = db.collection(USERS_COLLECTION).document(user_id)

    if not user_ref.get().exists:
        await update.message.reply_text("⚠️ That code points to a user that no longer exists. Contact support.")
        return ConversationHandler.END

    # Link the telegram account and burn the code
    user_ref.update({"telegram_id": telegram_id})
    code_doc.reference.update({"used": True})

    await update.message.reply_text(
        "✅ Logged in successfully!",
        reply_markup=main_menu_keyboard(is_logged_in=True),
    )
    return ConversationHandler.END


async def login_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Login cancelled.")
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Button (callback query) router — lets inline buttons reuse the same logic
# ---------------------------------------------------------------------------

async def button_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "myinfo":
        await myinfo_command(update, context)
    elif query.data == "logout":
        await logout_command(update, context)
    elif query.data == "help":
        await help_command(update, context)
    elif query.data == "about":
        await about_command(update, context)
    # "login" is handled by the ConversationHandler's own CallbackQueryHandler entry point


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    login_conv = ConversationHandler(
        entry_points=[
            CommandHandler("login", login_start),
            CallbackQueryHandler(login_start, pattern="^login$"),
        ],
        states={
            WAITING_FOR_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_receive_code)],
        },
        fallbacks=[CommandHandler("cancel", login_cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("about", about_command))
    app.add_handler(CommandHandler("myinfo", myinfo_command))
    app.add_handler(CommandHandler("logout", logout_command))
    app.add_handler(login_conv)
    app.add_handler(CallbackQueryHandler(button_router))

    logger.info("Bot starting (polling)...")
    app.run_polling()


if __name__ == "__main__":
    main()
