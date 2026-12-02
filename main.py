# -*- coding: utf-8 -*-
# main.py: запуск. Telegram-бот і сервер сторінки гри.
# Змінні Railway: BOT_TOKEN, PORT (8080), DATABASE_URL
import html
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telebot import types

from core import *  # noqa: F401,F403
from game import *  # noqa: F401,F403
from clanlogic import set_invite
from conquest import vote


def index_report():
    """Перевіряємо, що файли гри цілі (не обрізані під час копіювання)."""
    try:
        read = lambda n: open(os.path.join(HERE, n), encoding="utf-8").read()
        page, js, cjs, ljs = read("index.html"), read("app.js"), read("clans.js"), read("lock.js")
        logo = os.path.getsize(os.path.join(HERE, "logo.webp"))
    except OSError:
        return 0, 0, False
    ok = (page.rstrip().endswith("</html>") and 'id="end"' in page
          and js.rstrip().endswith("window.__ok=true;") and cjs.rstrip().endswith("window.__clans=true;")
          and ljs.rstrip().endswith("window.__lock=true;") and logo > 1000)
    return len(page.encode()), len(js.encode()) + len(cjs.encode()), ok


STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "application/javascript; charset=utf-8"),
          "/clans.js": ("clans.js", "application/javascript; charset=utf-8"),
          "/lock.js": ("lock.js", "application/javascript; charset=utf-8"),
          "/logo.webp": ("logo.webp", "image/webp")}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def api(self, path, data):
        tu = check_init(self.headers.get("X-Init-Data", ""))
        if not tu:
            return self.reply(401, {"error": "Відкрий гру через Telegram"})
        if time.time() < LAUNCH_AT and not (LOCK_ADMIN_BYPASS and tu["id"] == ADMIN_ID):
            return self.reply(200, {"locked": True, "launch_at": LAUNCH_AT, "now": time.time(),
                                    "label": launch_label()})
        try:
            with lock:
                self.reply(200, route(path, get_user(tu), data))
        except ApiError as e:
            self.reply(400, {"error": str(e)})

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in STATIC:
            name, ctype = STATIC[path]
            with open(os.path.join(HERE, name), "rb") as f:
                return self.reply(200, f.read(), ctype)
        if path == "/health":
            size, jsize, ok = index_report()
            return self.reply(200, f"ok index={size} app={jsize} bytes complete={'yes' if ok else 'NO'}".encode(), "text/plain")
        if path == "/api/state":
            return self.api(path, {})
        self.reply(404, b"Not found", "text/plain")

    def do_POST(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            data = {}
        self.api(self.path.split("?")[0], data)

    def log_message(self, *args):
        pass


# ---------- бот ----------
def webapp_url():
    url = os.environ.get("WEBAPP_URL")
    if url:
        return url.rstrip("/")
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    return f"https://{domain}" if domain else None


@bot.message_handler(commands=["start", "play"])
def on_start(message):
    url = webapp_url()
    text = "🎮 <b>Гра</b>\nНатисни кнопку, щоб відкрити карту."
    if time.time() < LAUNCH_AT:
        text += f"\n\n🔒 Гру відкриють: {launch_label()}."
    parts = message.text.split()
    if len(parts) > 1 and parts[1].startswith("clan_") and parts[1][5:].isdigit():
        fu = message.from_user
        with lock:
            u = get_user({"id": fu.id, "username": fu.username, "first_name": fu.first_name})
            cid = int(parts[1][5:])
            set_invite(u, cid)
            c = clans.get(cid)
        if c:
            text = (f"🛡 Тебе запросили в клан «{html.escape(c['name'])}».\n"
                    "Відкрий гру, обери свою область (вона має збігатися з областю клану) і прийми запрошення.")
    if not url:
        bot.reply_to(message, "⚠️ Адреса застосунку ще не налаштована.")
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🎮 Відкрити гру", web_app=types.WebAppInfo(url)))
    bot.send_message(message.chat.id, text, reply_markup=kb)


@bot.message_handler(commands=["timer"])
def on_timer(message):
    """/timer 10 — нова битва на 10 хвилин: карта і сторони скидаються."""
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    try:
        minutes = float(parts[1].replace(",", "."))
        if not 0 < minutes <= 24 * 60:
            raise ValueError
    except (IndexError, ValueError):
        bot.reply_to(message, "Напиши так: <code>/timer 10</code> (10 хвилин)")
        return
    total = int(minutes * 60)
    with lock:
        new = {"id": battle["id"] + 1, "end": time.time() + total, "total": total,
                  "px": fresh_pixels(), "teams": {}, "cd": {}, "over": False, "winner": None}
        battle.clear()
        battle.update(new)
        put("battle", battle)
    bot.reply_to(message, f"⚔️ Битву №{battle['id']} розпочато на {minutes:g} хв.")


@bot.message_handler(commands=["timerstop"])
def on_timer_stop(message):
    if message.from_user.id != ADMIN_ID:
        return
    with lock:
        if battle["total"] > 0 and not battle.get("over"):
            battle["end"] = time.time()
            finish("time")
    bot.reply_to(message, "⏹ Битву завершено.")


@bot.pre_checkout_query_handler(func=lambda q: True)
def on_pre_checkout(q):
    ok = q.invoice_payload.startswith("w:")
    bot.answer_pre_checkout_query(q.id, ok=ok, error_message=None if ok else "Невірний платіж")


@bot.message_handler(content_types=["successful_payment"])
def on_paid(message):
    """Оплата зірками пройшла: нараховуємо W coins (один раз на кожен платіж)."""
    sp = message.successful_payment
    try:
        kind, uid, coins = sp.invoice_payload.split(":")
        uid, coins = int(uid), int(coins)
    except ValueError:
        return
    if (kind != "w" or uid != message.from_user.id or sp.currency != "XTR"
            or sp.total_amount != coins * STARS_PER_W):
        print("Платіж не збігається, пропущено:", sp.invoice_payload)
        return
    cid = sp.telegram_payment_charge_id
    with lock:
        u = users.get(uid)
        if cid in paid_ids or not u:
            return
        paid_ids.add(cid)
        put(f"pay:{cid}", {"user": uid, "w": coins})
        u["w"] += coins
        put(f"user:{uid}", u)
    bot.send_message(uid, f"✅ Поповнення пройшло: +{coins} W coins")


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("v:"))
def on_vote(call):
    """Кнопки ✅/❌ під запитанням «Чи готові ви завоювати свою область?»"""
    try:
        _, yn, ob = call.data.split(":", 2)
    except ValueError:
        return
    reply = vote(call.from_user.id, ob, yn == "y")
    bot.answer_callback_query(call.id, reply)
    if reply.startswith("Твій голос"):
        try:
            base = call.message.text.split("\n\nТвій голос")[0]
            bot.edit_message_text(base + "\n\n" + reply, call.message.chat.id, call.message.message_id,
                                  reply_markup=call.message.reply_markup)
        except Exception:
            pass


def run_bot():
    url = webapp_url()
    if url:
        try:
            bot.set_chat_menu_button(menu_button=types.MenuButtonWebApp(
                type="web_app", text="Грати", web_app=types.WebAppInfo(url)))
        except Exception as e:
            print("Кнопка меню не встановилась:", e)
    print("Бот запущено...")
    while True:   # якщо Telegram видав помилку (наприклад 409 під час оновлення), пробуємо знову
        try:
            bot.infinity_polling(skip_pending=True)
        except Exception as e:
            print("Помилка опитування, повтор через 5 с:", e)
            time.sleep(5)


if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    threading.Thread(target=watcher, daemon=True).start()
    size, jsize, ok = index_report()
    print(f"index.html {size} байт, app.js {jsize} байт: " + ("цілі" if ok else "ОБРІЗАНІ АБО ПОШКОДЖЕНІ, завантаж файли повністю"))
    print("Сервер на порту", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
