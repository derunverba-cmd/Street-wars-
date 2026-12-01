# -*- coding: utf-8 -*-
# conquest.py: завоювання області. Опитування в боті, підготовка 3 хвилини, війна 24 години, удари кланів.
import threading
import time
from collections import Counter, deque

from telebot import types

from core import *  # noqa: F401,F403
from regions import GRID, REGIONS

MIN_YES = 1               # скільки голосів ✅ потрібно (для тестів 1, потім підняти до 5)
POLL_SECONDS = 600        # скільки триває опитування в боті
PREP_SECONDS = 180        # підготовка до воєнного стану: 3 хвилини
WAR_SECONDS = 24 * 3600   # війна: 24 години
PRIZE_FREE_SPINS = 1      # переможцям: безкоштовні спроби рулетки


def _name(ob):
    return next(r["name"] for r in REGIONS if r["id"] == ob)


def _loc(name):
    """Назва в місцевому відмінку: Львівська область -> Львівській області."""
    if name.endswith("ька область"):
        return name[:-len("ька область")] + "ькій області"
    if name.endswith("(місто)"):
        return "місті " + name.replace(" (місто)", "")
    return name


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _players(ob):
    return [i for i, u in users.items() if u.get("oblast") == ob]


def _nbrs(i, W, H):
    x, y = i % W, i // W
    if x > 0:
        yield i - 1
    if x < W - 1:
        yield i + 1
    if y > 0:
        yield i - W
    if y < H - 1:
        yield i + W


def _equipped(u):
    eq = u.get("equipped")
    if eq in u["owned"]:
        return eq
    return u["owned"][0] if u["owned"] else None


def _counts(ob):
    c = Counter(own_get(ob))
    c.pop(0, None)
    return c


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
    cd = w.get("cd", {}).get(str(u["id"]), 0) if st == "war" else 0
    out["user"]["hit_left"] = int(max(0, cd - time.time()) + 0.999)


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
    _send(_players(ob), f"⚔️ <b>Чи готові ви завоювати свою область?</b>\n{_name(ob)}\n"
                        f"Клан «{_esc(c['name'])}» пропонує почати війну. Потрібно щонайменше {MIN_YES} ✅.", kb)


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


def _begin_war(ob, w, now):
    g, own = GRID[ob], own_get(ob)
    for c in clans.values():       # стартові клітинки клінів належать їм
        if c["oblast"] == ob and c["start"] and not own[c["start"][1] * g["w"] + c["start"][0]]:
            own[c["start"][1] * g["w"] + c["start"][0]] = c["id"]
    own_save(ob)
    w.update(state="war", war_end=now + WAR_SECONDS, cd={})
    put(f"war:{ob}", w)
    _send(_players(ob), f"⚔️ <b>ВІЙНА ПОЧАЛАСЬ У {_loc(_name(ob)).upper()}!</b>\nТривалість: 24 години.")


def finish_war(ob, reason, cid=None):
    """Кінець війни: клан захопив усе (reason='all') або вийшов час (reason='time', перемагає той, у кого більше клітинок)."""
    w, cnt = wars[ob], _counts(ob)
    winner = clans.get(cid) if reason == "all" else None
    if reason != "all":
        ranked = sorted(((n, i) for i, n in cnt.items() if i in clans), reverse=True)
        if ranked and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
            winner = clans[ranked[0][1]]
    w.update(state="idle", result=winner["id"] if winner else 0)
    w.pop("cd", None)
    put(f"war:{ob}", w)
    loc, total = _loc(_name(ob)), GRID[ob]["mask"].count("1")
    if not winner:
        _send(_players(ob), f"⏱ Час війни у {loc} вийшов. Переможця немає: клани мають однакову кількість клітинок.")
        return
    for uid in winner["members"]:
        if uid in users:
            users[uid]["free_spins"] = users[uid].get("free_spins", 0) + PRIZE_FREE_SPINS
            put(f"user:{uid}", users[uid])
    n, nm = cnt.get(winner["id"], 0), _esc(winner["name"])
    if reason == "all":
        text = f"🏆 <b>Клан «{nm}» завоював усю територію у {loc} і переміг!</b>"
    else:
        text = f"⏱ <b>Час війни у {loc} вийшов.</b>\nПереміг клан «{nm}»: {n} клітинок ({n / total * 100:.1f}%)."
    _send(_players(ob), text + "\nПереможці отримали безкоштовну спробу рулетки. Карта лишається такою, як є.")


def hit(u, d):
    """Удар клану: беремо клітинки з прицілу, починаючи від лінії фронту."""
    c = clans.get(u.get("clan"))
    if not c:
        raise ApiError("Щоб битись, потрібен клан")
    ob = c["oblast"]
    w = wars.get(ob)
    if not w or w["state"] != "war":
        raise ApiError("Війна зараз не йде")
    now, cd = time.time(), w.setdefault("cd", {})
    wait = cd.get(str(u["id"]), 0) - now
    if wait > 0:
        m, s = divmod(int(wait + 0.999), 60)
        raise ApiError(f"Зачекай ще {m}:{s:02d} до наступного удару")
    g = GRID[ob]
    W, H, mask = g["w"], g["h"], g["mask"]
    try:
        x, y = int(d["x"]), int(d["y"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("Обери ціль на карті")
    if not (0 <= x < W and 0 <= y < H):
        raise ApiError("Обери ціль на карті")
    own, cid, item = own_get(ob), c["id"], _equipped(u)
    n, r = rng.randint(*POWER.get(item, (1, 1))), aim_of(item)
    area = {yy * W + xx for yy in range(max(0, y - r), min(H, y + r + 1))
            for xx in range(max(0, x - r), min(W, x + r + 1)) if mask[yy * W + xx] == "1"}
    front = [i for i in area if own[i] != cid and any(own[j] == cid for j in _nbrs(i, W, H))]
    if not front:
        raise ApiError("У прицілі немає лінії фронту: наведи ближче до межі твоєї території")
    rng.shuffle(front)
    queue, seen, taken = deque(front), set(front), []
    while queue and len(taken) < n:
        i = queue.popleft()
        taken.append(i)
        for j in _nbrs(i, W, H):
            if j in area and j not in seen and own[j] != cid:
                seen.add(j)
                queue.append(j)
    for i in taken:
        own[i] = cid
    cd[str(u["id"])] = now + COOLDOWN.get(item, 120)
    own_save(ob)
    put(f"war:{ob}", w)
    if _counts(ob).get(cid, 0) == mask.count("1"):
        finish_war(ob, "all", cid)


def tick():
    """Щосекунди: опитування спливло, підготовка закінчилась, час війни вийшов."""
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
            _begin_war(ob, w, now)
        elif st == "war" and now >= w["war_end"]:
            finish_war(ob, "time")
