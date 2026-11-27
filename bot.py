# -*- coding: utf-8 -*-
# Бот + сервер для веб апу (все в одному файлі)
# Змінні Railway: BOT_TOKEN, PORT (8080). Адреса сайту береться автоматично.
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import telebot
from telebot import types

TOKEN = os.environ["BOT_TOKEN"]
PORT = int(os.environ.get("PORT", "8080"))
HERE = os.path.dirname(os.path.abspath(__file__))

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")


def webapp_url():
    url = os.environ.get("WEBAPP_URL")
    if url:
        return url.rstrip("/")
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    return f"https://{domain}" if domain else None


class Handler(BaseHTTPRequestHandler):
    """Віддає тільки сторінку веб апу, більше нічого з репозиторію не видно."""

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                body = f.read()
            ctype, code = "text/html; charset=utf-8", 200
        elif path == "/health":
            body, ctype, code = b"ok", "text/plain", 200
        else:
            body, ctype, code = b"Not found", "text/plain", 404
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@bot.message_handler(commands=["start", "play"])
def on_start(message):
    url = webapp_url()
    if not url:
        bot.reply_to(message, "⚠️ Адреса застосунку ще не налаштована.")
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🎮 Відкрити гру", web_app=types.WebAppInfo(url)))
    bot.send_message(message.chat.id,
                     "🎮 <b>Гра</b>\nНатисни кнопку, щоб відкрити карту.",
                     reply_markup=kb)


def run_bot():
    url = webapp_url()
    if url:
        try:
            bot.set_chat_menu_button(
                menu_button=types.MenuButtonWebApp("Грати", types.WebAppInfo(url)))
        except Exception as e:
            print("Кнопка меню не встановилась:", e)
    print("Бот запущено...")
    bot.infinity_polling(skip_pending=True)


if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    print("Сервер на порту", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
