# -*- coding: utf-8 -*-
# Бот + сервер гри: піксельна битва синіх і червоних.
# Змінні Railway: BOT_TOKEN, PORT (8080), DATABASE_URL (для збереження даних)
import hashlib
import hmac
import json
import os
import random
import threading
import time
import urllib.parse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg2
import telebot
from telebot import types

TOKEN = os.environ["BOT_TOKEN"]
PORT = int(os.environ.get("PORT", "8080"))
DB_URL = os.environ.get("DATABASE_URL")
HERE = os.path.dirname(os.path.abspath(__file__))

ADMIN_ID = 7660211311          # тільки він запускає битву
W = H = 64                     # розмір піксельної карти
HIT_COOLDOWN = 1.0             # пауза між ударами, секунд
ITEMS = {"blue": ("d", 25), "green": ("d", 25)}     # що продається в магазині: (валюта, ціна)
POWER = {"blue": 2, "green": 2, "red": 3, "bat": 5, "air": 15}   # скільки пікселів б'є предмет (без предмета 1)
ITEM_NAMES = {"blue": "Сині рукавиці", "green": "Зелені рукавиці", "red": "Червоні рукавиці",
              "bat": "Біта", "air": "Пневматична зброя"}
PRIZES = [("red", 14.99), ("bat", 15), ("air", 0.01), ("d2", 40), ("d1", 30)]   # рулетка, шанси в %
SPIN_COOLDOWN = 24 * 3600      # рулетка раз на 24 години
DUP_BONUS_D = 2                # якщо предмет з рулетки вже є, замість нього стільки D coins
rng = random.SystemRandom()
PROMOS = {"start": {"w": 0, "d": 50}}

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
lock = threading.RLock()


class ApiError(Exception):
    pass


# ---------- збереження (PostgreSQL) ----------
_conn = None


def db(sql, params=()):
    global _conn
    if not DB_URL:
        return []
    for attempt in (1, 2):
        try:
            if _conn is None or _conn.closed:
                _conn = psycopg2.connect(DB_URL)
                _conn.autocommit = True
            with _conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall() if cur.description else []
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            _conn = None
            if attempt == 2:
                raise


def put(key, val):
    db("INSERT INTO kv(key, value) VALUES(%s, %s) "
       "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (key, json.dumps(val)))


def fresh_pixels():
    return "".join("b" if x < W // 2 else "r" for _ in range(H) for x in range(W))


users = {}
last_hit = {}
battle = {"id": 0, "end": 0.0, "total": 0, "px": fresh_pixels(), "teams": {}}

if DB_URL:
    db("CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT)")
    for k, v in db("SELECT key, value FROM kv"):
        if k == "battle":
            battle = json.loads(v)
        elif k.startswith("user:"):
            users[int(k[5:])] = json.loads(v)
    print("База підключена, гравців:", len(users))
else:
    print("УВАГА: DATABASE_URL не задано, дані не зберігаються після перезапуску")


# ---------- перевірка, що запит прийшов із Telegram ----------
def check_init(init):
    try:
        d = dict(urllib.parse.parse_qsl(init, keep_blank_values=True))
        got = d.pop("hash")
        text = "\n".join(f"{k}={d[k]}" for k in sorted(d))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        want = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(want, got) or time.time() - int(d["auth_date"]) > 86400:
            return None
        return json.loads(d["user"])
    except Exception:
        return None


def get_user(tu):
    uid = tu["id"]
    name = "@" + tu["username"] if tu.get("username") else tu.get("first_name", "Гравець")
    u = users.get(uid)
    if not u:
        u = {"id": uid, "name": name, "w": 0, "d": 0, "level": 1, "owned": [], "used": []}
        users[uid] = u
        put(f"user:{uid}", u)
    elif u["name"] != name:
        u["name"] = name
        put(f"user:{uid}", u)
    return u


def equipped_of(u):
    eq = u.get("equipped")
    if eq in u["owned"]:
        return eq
    return u["owned"][0] if u["owned"] else None


def give(u, item):
    u["owned"].append(item)
    if not u.get("equipped"):
        u["equipped"] = item


def state_for(u):
    now = time.time()
    left = max(0, int(battle["end"] - now))
    return {
        "user": {"id": u["id"], "name": u["name"], "w": u["w"], "d": u["d"],
                 "level": u["level"], "owned": u["owned"], "equipped": equipped_of(u),
                 "spin_left": max(0, int(SPIN_COOLDOWN - (now - u.get("spin_at", 0)))),
                 "team": battle["teams"].get(str(u["id"]))},
        "battle": {"id": battle["id"], "running": left > 0, "remaining": left,
                   "finished": battle["total"] > 0 and left == 0, "total": battle["total"],
                   "w": W, "h": H, "px": battle["px"]},
    }


def nbrs(i):
    x, y = i % W, i // W
    if x > 0:
        yield i - 1
    if x < W - 1:
        yield i + 1
    if y > 0:
        yield i - W
    if y < H - 1:
        yield i + W


def hit(u, d, now, running):
    team = battle["teams"].get(str(u["id"]))
    if not running:
        raise ApiError("Битва зараз не йде")
    if not team:
        raise ApiError("Спершу обери сторону")
    if now - last_hit.get(u["id"], 0) < HIT_COOLDOWN:
        raise ApiError("Не так швидко")
    try:
        x, y = int(d["x"]), int(d["y"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("Обери піксель на карті")
    if not (0 <= x < W and 0 <= y < H):
        raise ApiError("Обери піксель на карті")
    px = list(battle["px"])
    start = y * W + x
    if px[start] == team:
        raise ApiError("Це твоя територія, обери ворожу")
    if not any(px[j] == team for j in nbrs(start)):
        raise ApiError("Бити можна тільки по лінії фронту, обери світліший піксель")
    dmg = POWER.get(equipped_of(u), 1)
    queue, seen, taken = deque([start]), {start}, []
    while queue and len(taken) < dmg:       # удар розходиться від вибраного пікселя по ворожих
        i = queue.popleft()
        taken.append(i)
        for j in nbrs(i):
            if j not in seen and px[j] != team:
                seen.add(j)
                queue.append(j)
    for i in taken:
        px[i] = team
    battle["px"] = "".join(px)
    last_hit[u["id"]] = now
    put("battle", battle)


def spin(u, now):
    if now - u.get("spin_at", 0) < SPIN_COOLDOWN:
        raise ApiError("Рулетку можна крутити раз на 24 години")
    pid = rng.choices([p for p, _ in PRIZES], [w for _, w in PRIZES])[0]
    u["spin_at"] = now
    if pid in ("d1", "d2"):
        n = int(pid[1])
        u["d"] += n
        text = f"Ти виграв {n} D coins"
    elif pid in u["owned"]:
        u["d"] += DUP_BONUS_D
        text = f"{ITEM_NAMES[pid]} уже є, тому тримай {DUP_BONUS_D} D coins"
    else:
        give(u, pid)
        text = f"Ти виграв: {ITEM_NAMES[pid]}!"
    put(f"user:{u['id']}", u)
    return {"id": pid, "text": text}


def route(path, u, d):
    now = time.time()
    running = now < battle["end"]
    prize = None
    if path == "/api/team":
        if not running:
            raise ApiError("Битва зараз не йде")
        if str(u["id"]) in battle["teams"]:
            raise ApiError("Сторону вже обрано, змінити не можна")
        if d.get("team") not in ("b", "r"):
            raise ApiError("Невірна сторона")
        battle["teams"][str(u["id"])] = d["team"]
        put("battle", battle)
    elif path == "/api/hit":
        hit(u, d, now, running)
    elif path == "/api/buy":
        item = ITEMS.get(d.get("id"))
        if not item or d["id"] in u["owned"]:
            raise ApiError("Це вже куплено")
        cur, price = item
        if u[cur] < price:
            raise ApiError("Не вистачає " + cur.upper() + " coins")
        u[cur] -= price
        give(u, d["id"])
        put(f"user:{u['id']}", u)
    elif path == "/api/equip":
        if d.get("id") not in u["owned"]:
            raise ApiError("Цього предмета в тебе немає")
        u["equipped"] = d["id"]
        put(f"user:{u['id']}", u)
    elif path == "/api/spin":
        prize = spin(u, now)
    elif path == "/api/promo":
        code = str(d.get("code", "")).strip().lstrip("#").lower()
        p = PROMOS.get(code)
        if not p:
            raise ApiError("Промокод не знайдено")
        if code in u["used"]:
            raise ApiError("Цей промокод уже активовано")
        u["used"].append(code)
        u["w"] += p["w"]
        u["d"] += p["d"]
        put(f"user:{u['id']}", u)
    elif path != "/api/state":
        raise ApiError("Невідома дія")
    out = state_for(u)
    if prize:
        out["prize"] = prize
    return out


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
        try:
            with lock:
                self.reply(200, route(path, get_user(tu), data))
        except ApiError as e:
            self.reply(400, {"error": str(e)})

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.reply(200, f.read(), "text/html; charset=utf-8")
        if path == "/health":
            return self.reply(200, b"ok", "text/plain")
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
    if not url:
        bot.reply_to(message, "⚠️ Адреса застосунку ще не налаштована.")
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🎮 Відкрити гру", web_app=types.WebAppInfo(url)))
    bot.send_message(message.chat.id, "🎮 <b>Гра</b>\nНатисни кнопку, щоб відкрити карту.",
                     reply_markup=kb)


@bot.message_handler(commands=["timer"])
def on_timer(message):
    """/timer 10 — нова битва на 10 хвилин: карта і сторони скидаються."""
    global battle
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
        battle = {"id": battle["id"] + 1, "end": time.time() + total, "total": total,
                  "px": fresh_pixels(), "teams": {}}
        last_hit.clear()
        put("battle", battle)
    bot.reply_to(message, f"⚔️ Битву №{battle['id']} розпочато на {minutes:g} хв.")


@bot.message_handler(commands=["timerstop"])
def on_timer_stop(message):
    if message.from_user.id != ADMIN_ID:
        return
    with lock:
        battle["end"] = time.time()
        put("battle", battle)
    bot.reply_to(message, "⏹ Битву завершено.")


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
    print("Сервер на порту", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
