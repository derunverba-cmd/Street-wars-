# -*- coding: utf-8 -*-
# conquest.py: завоювання області. Опитування в боті, підготовка 3 хвилини, війна 24 години.
import threading
import time

from telebot import types

from core import *  # noqa: F401,F403
from regions import REGIONS

MIN_YES = 1               # скільки голосів ✅ потрібно (для тестів 1, потім підняти до 5)
POLL_SECONDS = 600        # скільки триває опитування в боті
PREP_SECONDS = 180        # підготовка до воєнного стану: 3 хвилини
WAR_SECONDS = 24 * 3600   # війна: 24 години


def _name(ob):
    return next(r["name"] for r in REGIONS if r["id"] == ob)


def _loc(name):
    """Назва в місцевому відмінку: Львівська область -> Львівській області."""
    if name.endswith("ька область"):
        return name[:-len("ька область")] + "ькій області"
    if name.endswith("(місто)"):
        return "місті " + name.replace(" (місто)", "")
    return name


def _players(ob):
    return [i for i, u in users.items() if u.get("oblast") == ob]


def _send(ids, text, markup=None):
    def run():
        for i in ids:
            try:
                bot.send_message(i, text, reply_markup=markup)
            except Exception:
                pass
            time.sleep(0.05)
    threading.Thread(target=run, daemon=True).start()


def add_state(u, out):
    ob = u.get("oblast")
    w = wars.get(ob) if ob else None
    st = w["state"] if w else "idle"
    key = {"poll": "until", "prep": "prep_end", "war": "war_end"}.get(st)
    out["war"] = {"state": st, "need": MIN_YES,
                  "left": max(0, int(w[key] - time.time())) if key else 0,
                  "yes": len(w["yes"]) if st == "poll" else 0}


def start(u):
    """Засновник клану починає опитування: усім гравцям області йде запитання в бот."""
    c = clans.get(u.get("clan"))
    if not c or c["owner"] != u["id"]:
        raise ApiError("Завоювання починає засновник клану")
    if not c["start"]:
        raise ApiError("Спершу закріпи стартову клітинку клану")
    ob = c["oblast"]
    w = wars.setdefault(ob, {"state": "idle"})
    if w["state"] != "idle":
        raise ApiError("У цій області вже йде опитування або війна")
    w.clear()
    w.update({"state": "poll", "by": c["id"], "yes": [], "no": [], "until": time.time() + POLL_SECONDS})
    put(f"war:{ob}", w)
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("✅", callback_data=f"v:y:{ob}"),
           types.InlineKeyboardButton("❌", callback_data=f"v:n:{ob}"))
    esc = c["name"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    _send(_players(ob), f"⚔️ <b>Чи готові ви завоювати свою область?</b>\n{_name(ob)}\n"
                        f"Клан «{esc}» пропонує почати війну. Потрібно щонайменше {MIN_YES} ✅.", kb)


def vote(uid, ob, yes):
    """Голос із кнопок ✅/❌ у боті. Повертає текст відповіді гравцю."""
    with lock:
        u, w = users.get(uid), wars.get(ob)
        if not u or u.get("oblast") != ob:
            return "Це опитування не для твоєї області"
        if not w or w["state"] != "poll":
            return "Опитування вже закінчилось"
        for k in ("yes", "no"):
            if uid in w[k]:
                w[k].remove(uid)
        w["yes" if yes else "no"].append(uid)
        if len(w["yes"]) >= MIN_YES:
            w.update(state="prep", prep_end=time.time() + PREP_SECONDS)
            _send(_players(ob), f"🛡 <b>ПІДГОТОВКА ДО ВОЄННОГО СТАНУ У {_loc(_name(ob)).upper()} 3 ХВИЛИНИ</b>")
        put(f"war:{ob}", w)
        return "Твій голос: " + ("✅" if yes else "❌")


def tick():
    """Щосекунди: опитування закінчилось, підготовка закінчилась, війна закінчилась."""
    now = time.time()
    for ob, w in list(wars.items()):
        st = w["state"]
        if st == "poll" and now >= w["until"]:
            w["state"] = "idle"
            put(f"war:{ob}", w)
            c = clans.get(w.get("by"))
            if c:
                _send([c["owner"]], "Опитування закінчилось: не набралось голосів ✅.")
        elif st == "prep" and now >= w["prep_end"]:
            w.update(state="war", war_end=now + WAR_SECONDS)
            put(f"war:{ob}", w)
            _send(_players(ob), f"⚔️ <b>ВІЙНА ПОЧАЛАСЬ У {_loc(_name(ob)).upper()}!</b>\nТривалість: 24 години.")
        elif st == "war" and now >= w["war_end"]:
            w["state"] = "idle"
            put(f"war:{ob}", w)
            _send(_players(ob), f"🏁 Війна у {_loc(_name(ob))} закінчилась. Карта лишається такою, як є.")
