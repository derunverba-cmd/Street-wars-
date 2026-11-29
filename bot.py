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
ITEMS = {"blue": ("d", 25), "green": ("d", 25)}     # що продається в магазині: (валюта, ціна)
POWER = {None: (1, 1), "blue": (2, 2), "green": (2, 2), "red": (3, 3), "bat": (5, 5), "air": (15, 15),
         "knife": (10, 15), "bgloves": (5, 10), "stone": (3, 7), "board": (1, 5), "stick": (2, 2)}   # клітинок за удар (мін, макс)
COOLDOWN = {None: 120, "blue": 120, "green": 120, "red": 120, "bgloves": 120, "bat": 300, "air": 900,
            "knife": 600, "stone": 180, "board": 180, "stick": 120}   # пауза між ударами, секунд
ITEM_NAMES = {"blue": "Сині рукавиці", "green": "Зелені рукавиці", "red": "Червоні рукавиці",
              "bat": "Біта", "air": "Пневматична зброя", "knife": "Бронзовий ніж",
              "bgloves": "Бронзові рукавиці", "stone": "Камінь", "board": "Дошка", "stick": "Палка"}


def aim_of(item):
    """Радіус прицілу в клітинках = середня сила удару (камінь 3-7 -> +-5)."""
    lo, hi = POWER.get(item, (1, 1))
    return int((lo + hi) / 2 + 0.5)


PRIZES = [("red", 14.99), ("bat", 15), ("air", 0.01), ("d2", 40), ("d1", 30)]   # рулетка, шанси в %
SPIN_COOLDOWN = 24 * 3600      # рулетка раз на 24 години
DUP_BONUS_D = 2                # якщо предмет з рулетки вже є, замість нього стільки D coins
rng = random.SystemRandom()
CASES = {"bronze": {"cur": "w", "price": 20,
                    "drops": [("knife", 0.01), ("bgloves", 0.01), ("stone", 25), ("board", 35), ("stick", 39.98)]}}
PRIZE_ON_TIME_WIN = True       # приз переможцям і тоді, коли битва закінчилась за часом
STARS_PER_W = 2               # скільки зірок Telegram коштує 1 W coin
MAX_TOPUP_W = 5000             # максимум W coins за одне поповнення
PROMOS = {"start": {"w": 0, "d": 100}}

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
                _conn = psycopg2.connect(DB_URL, connect_timeout=5, keepalives=1, keepalives_idle=30,
                                 keepalives_interval=10, keepalives_count=3,
                                 options="-c statement_timeout=8000")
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
paid_ids = set()               # вже зараховані платежі, щоб не нарахувати двічі
battle = {"id": 0, "end": 0.0, "total": 0, "px": fresh_pixels(), "teams": {}, "cd": {}, "over": False, "winner": None}

if DB_URL:
    db("CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT)")
    for k, v in db("SELECT key, value FROM kv"):
        if k == "battle":
            battle = json.loads(v)
            battle.setdefault("cd", {})
            battle.setdefault("over", time.time() >= battle["end"])
        elif k.startswith("pay:"):
            paid_ids.add(k[4:])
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
                 "free_spins": u.get("free_spins", 0), "aim": aim_of(equipped_of(u)),
                 "hit_left": int(max(0, battle.get("cd", {}).get(str(u["id"]), 0) - now) + 0.999),
                 "team": battle["teams"].get(str(u["id"]))},
        "battle": {"id": battle["id"], "running": left > 0, "remaining": left,
                   "finished": battle["total"] > 0 and left == 0, "total": battle["total"],
                   "w": W, "h": H, "px": battle["px"], "winner": battle.get("winner")},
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
    wait = battle.setdefault("cd", {}).get(str(u["id"]), 0) - now
    if wait > 0:
        m, sec = divmod(int(wait + 0.999), 60)
        raise ApiError(f"Зачекай ще {m}:{sec:02d} до наступного удару")
    try:
        x, y = int(d["x"]), int(d["y"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("Обери ціль на карті")
    if not (0 <= x < W and 0 <= y < H):
        raise ApiError("Обери ціль на карті")
    item = equipped_of(u)
    lo, hi = POWER.get(item, (1, 1))
    n, r = rng.randint(lo, hi), aim_of(item)
    px = list(battle["px"])
    area = {yy * W + xx for yy in range(max(0, y - r), min(H, y + r + 1))
            for xx in range(max(0, x - r), min(W, x + r + 1))}      # зона прицілу
    front = [i for i in area if px[i] != team and any(px[j] == team for j in nbrs(i))]
    if not front:
        raise ApiError("У прицілі немає лінії фронту, наведи ближче до ворожої межі")
    rng.shuffle(front)
    queue, seen, taken = deque(front), set(front), []
    while queue and len(taken) < n:      # беремо ворожі клітинки від лінії фронту вглиб прицілу
        i = queue.popleft()
        taken.append(i)
        for j in nbrs(i):
            if j in area and j not in seen and px[j] != team:
                seen.add(j)
                queue.append(j)
    for i in taken:
        px[i] = team
    battle["px"] = "".join(px)
    battle["cd"][str(u["id"])] = now + COOLDOWN.get(item, 120)
    put("battle", battle)
    check_battle()



def award(u, pid):
    if pid in u["owned"]:
        u["d"] += DUP_BONUS_D
        return f"{ITEM_NAMES[pid]} уже є, тому тримай {DUP_BONUS_D} D coins"
    give(u, pid)
    return f"Ти виграв: {ITEM_NAMES[pid]}!"


def spin(u, now):
    if u.get("free_spins", 0) > 0:        # безкоштовна спроба за перемогу
        u["free_spins"] -= 1
    elif now - u.get("spin_at", 0) < SPIN_COOLDOWN:
        raise ApiError("Рулетку можна крутити раз на 24 години")
    else:
        u["spin_at"] = now
    pid = rng.choices([p for p, _ in PRIZES], [w for _, w in PRIZES])[0]
    if pid in ("d1", "d2"):
        n = int(pid[1])
        u["d"] += n
        text = f"Ти виграв {n} D coins"
    else:
        text = award(u, pid)
    put(f"user:{u['id']}", u)
    return {"id": pid, "text": text}


def open_case(u, case):
    drops = case["drops"]
    pid = rng.choices([p for p, _ in drops], [w for _, w in drops])[0]
    text = award(u, pid)
    put(f"user:{u['id']}", u)
    return {"id": pid, "text": text}


def notify_all(text):
    for uid in list(users):
        try:
            bot.send_message(uid, text)
        except Exception:
            pass
        time.sleep(0.05)


def finish(reason):
    """Підсумок битви: переможець за кількістю землі, приз і повідомлення всім."""
    battle["over"] = True
    px = battle["px"]
    nb, total = px.count("b"), len(px)
    pb = nb / total * 100
    winner = "b" if nb * 2 > total else "r" if nb * 2 < total else None
    battle["winner"], battle["reason"] = winner, reason
    won = {"b": "сині", "r": "червоні"}.get(winner)
    prize = winner and (reason == "all" or PRIZE_ON_TIME_WIN)
    if prize:
        for uid, t in battle["teams"].items():
            if t == winner and int(uid) in users:
                w = users[int(uid)]
                w["free_spins"] = w.get("free_spins", 0) + 1
                put(f"user:{uid}", w)
    put("battle", battle)
    num = battle["id"]
    if not winner:
        text = f"⏱ Битву №{num} завершено: нічия, {pb:.1f}% на {100 - pb:.1f}%."
    elif reason == "all":
        text = f"🏆 Битву №{num} виграли {won}: вони захопили всю територію! Переможці отримали 1 безкоштовну спробу рулетки."
    else:
        text = (f"⏱ Час вийшов! У битві №{num} перемогли {won}: сині {pb:.1f}%, червоні {100 - pb:.1f}%."
                + (" Переможці отримали 1 безкоштовну спробу рулетки." if prize else ""))
    threading.Thread(target=notify_all, args=(text,), daemon=True).start()


def check_battle():
    """Час вийшов або одна команда захопила все: завершуємо битву."""
    if battle["total"] == 0 or battle.get("over"):
        return
    nb, now = battle["px"].count("b"), time.time()
    if nb == 0 or nb == len(battle["px"]):
        battle["end"] = min(battle["end"], now)     # таймер зупиняється
        finish("all")
    elif now >= battle["end"]:
        finish("time")


def watcher():
    while True:
        time.sleep(1)
        try:
            with lock:
                check_battle()
        except Exception as e:
            print("Помилка перевірки битви:", e)


def route(path, u, d):
    now = time.time()
    running = now < battle["end"]
    prize = None
    extra = None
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
    elif path == "/api/case":
        case = CASES.get(d.get("id"))
        if not case:
            raise ApiError("Такого кейса немає")
        if u[case["cur"]] < case["price"]:
            raise ApiError("Не вистачає " + case["cur"].upper() + " coins")
        u[case["cur"]] -= case["price"]
        prize = open_case(u, case)
    elif path == "/api/topup":
        try:
            n = int(d.get("w"))
        except (TypeError, ValueError):
            raise ApiError("Вкажи, скільки W coins поповнити")
        if not 1 <= n <= MAX_TOPUP_W:
            raise ApiError(f"Можна поповнити від 1 до {MAX_TOPUP_W} W coins")
        link = bot.create_invoice_link(
            title="Поповнення W coins", description=f"{n} W coins за {n * STARS_PER_W} ⭐",
            payload=f"w:{u['id']}:{n}", provider_token="", currency="XTR",
            prices=[types.LabeledPrice(label=f"{n} W coins", amount=n * STARS_PER_W)])
        extra = {"link": link}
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
    if extra:
        out.update(extra)
    return out


def index_report():
    """Перевіряємо, що index.html на сервері цілий (не обрізаний під час копіювання)."""
    try:
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
            t = f.read()
    except OSError:
        return 0, False
    ok = t.rstrip().endswith("</html>") and 'id="end"' in t and t.count("<script") == t.count("</script>")
    return len(t.encode()), ok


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
            size, ok = index_report()
            return self.reply(200, f"ok index={size} bytes complete={'yes' if ok else 'NO'}".encode(), "text/plain")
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
                  "px": fresh_pixels(), "teams": {}, "cd": {}, "over": False, "winner": None}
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
    size, ok = index_report()
    print(f"index.html: {size} байт, {
