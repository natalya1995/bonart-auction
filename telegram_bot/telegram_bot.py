import os
import sys

# Django init
sys.path.append('/var/www/bonart-auction')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'bonart_auction.settings')

import django
django.setup()

# Далее — импорт библиотек и логика
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from auctions.utils import send_telegram_message

TOKEN = "7328241609:AAEykAshzlBpX0CGIkAGcVDLTHtAM_R0Bu8"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await update.message.reply_text(
        f"✥ Добро пожаловать в BonArt Auction! ✥\n\n"
        f"Ваш <b>chat_id</b>: <code>{chat_id}</code>\n"
        f"Используйте его для подключения уведомлений на сайте.\n\n"
        f"🌐 <a href='https://auction.bonart.kz/profile/'>Перейти в профиль на сайте BonArt</a>",
        parse_mode="HTML"
    )

def main():
    application = Application.builder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.run_polling()

if __name__ == "__main__":
    main()