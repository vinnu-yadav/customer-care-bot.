# Telegram Login Bot (Firebase-backed)

## Setup

1. **Install dependencies**
   ```
   pip install -r requirements.txt
   ```

2. **Get a bot token**
   Talk to [@BotFather](https://t.me/BotFather) on Telegram → `/newbot` → copy the token.

3. **Get Firebase service account credentials**
   Firebase Console → Project Settings → Service Accounts → "Generate new private key".
   Save the downloaded JSON as `serviceAccountKey.json` in this folder (never commit it).

4. **Configure environment**
   Copy `.env.example` to `.env` and fill in:
   ```
   BOT_TOKEN=xxxxx
   FIREBASE_CREDENTIALS_PATH=serviceAccountKey.json
   ```

5. **Firestore structure**

   `users/{doc_id}`
   ```json
   {
     "name": "Jane Doe",
     "email": "jane@example.com",
     "phone": "+1234567890",
     "telegram_id": null
   }
   ```

   `login_codes/{doc_id}`
   ```json
   {
     "code": "ABC123",
     "user_id": "<matching users doc id>",
     "used": false
   }
   ```
   Generate these codes however you like — from your existing app, a script, or
   an admin panel — whenever a user requests to link their Telegram account.

6. **Run**
   ```
   python bot.py
   ```

## How it works

- `/start` shows a menu that adapts based on whether the Telegram user is linked to a Firebase account.
- `/login` (or the Login button) starts a short conversation: bot asks for the code, user sends it as a plain message, bot verifies it against `login_codes`, then writes `telegram_id` onto the matching `users` doc.
- `/myinfo` looks up the `users` doc where `telegram_id` matches the current chat and prints every field.
- `/logout` removes the `telegram_id` field, unlinking the account.
- Inline buttons call the same handler functions as the slash commands, so behavior stays consistent whether someone types or taps.

## Notes

- This deploys as a long-running process (`run_polling`). For production, consider a VPS/Railway/Render, or switch to webhooks.
- Login codes should probably expire — add a `created_at` timestamp and check it in `login_receive_code` if you want that.
- Never commit `serviceAccountKey.json` or `.env` — add both to `.gitignore`.
