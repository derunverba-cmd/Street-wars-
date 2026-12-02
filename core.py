# -*- coding: utf-8 -*-
# core.py: налаштування, база даних і спільний стан гри.
# Змінні Railway: BOT_TOKEN, PORT (8080), DATABASE_URL
import hashlib
import hmac
import json
import os
import random
import threading
import time
import urllib.parse

import psycopg2
import telebot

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
clans = {}                     # клани: id -> дані клану
wars = {}                      # війни за області: id області -> стан
owners = {}                    # власність клітинок: id області -> [[клан, довжина], ...]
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
        elif k.startswith("own:"):
            owners[k[4:]] = json.loads(v)
        elif k.startswith("war:"):
            wars[k[4:]] = json.loads(v)
        elif k.startswith("clan:"):
            clans[int(k[5:])] = json.loads(v)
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


# ---------- власність клітинок областей (0 = нічия, інакше id клану) ----------
from regions import GRID  # noqa: E402

_own = {}


def _rle(lst):
    out = []
    for v in lst:
        if out and out[-1][0] == v:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return out


def own_get(ob):
    if ob not in _own:
        size = GRID[ob]["w"] * GRID[ob]["h"]
        lst = [v for v, n in owners.get(ob, []) for _ in range(n)]
        _own[ob] = lst if len(lst) == size else [0] * size
        g, changed = GRID[ob], False
        for cl in clans.values():      # стартові клітинки старих кланів теж належать їм
            if cl["oblast"] == ob and cl["start"]:
                i = cl["start"][1] * g["w"] + cl["start"][0]
                if not _own[ob][i]:
                    _own[ob][i], changed = cl["id"], True
        if changed:
            own_save(ob)
    return _own[ob]


def own_save(ob):
    owners[ob] = _rle(_own[ob])
    put(f"own:{ob}", owners[ob])


def own_rle(ob):
    return _rle(own_get(ob))


# ---------- відкриття гри: до цього часу всередину не пускаємо ----------
from datetime import datetime  # noqa: E402

_la = os.environ.get("LAUNCH_AT", "2026-12-04T15:00:00+02:00")   # п'ятниця 4 грудня, 15:00 за Києвом
_LA_DT = None if _la.lower() in ("", "off", "0") else datetime.fromisoformat(_la)
LAUNCH_AT = _LA_DT.timestamp() if _LA_DT else 0
LOCK_ADMIN_BYPASS = True       # адміністратор може заходити до відкриття (для перевірки)


def launch_label():
    days = ["понеділок", "вівторок", "середа", "четвер", "п’ятниця", "субота", "неділя"]
    months = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
              "вересня", "жовтня", "листопада", "грудня"]
    d = _LA_DT
    return f"{days[d.weekday()]}, {d.day} {months[d.month - 1]}, {d:%H:%M}" if d else ""
