# -*- coding: utf-8 -*-
# game.py: правила гри (удари, предмети, рулетка, кейси, кінець битви).
import threading
import time
from collections import deque

from telebot import types

from core import *  # noqa: F401,F403
import clanlogic
import conquest
from regions import GRID, REGIONS


def equipped_of(u):
    eq = u.get("equipped")
    if eq in u["owned"]:
        return eq
    return u["owned"][0] if u["owned"] else None


def give(u, item):
    u["owned"].append(item)
    if not u.get("equipped"):
        u["equipped"] = item


def _state_base(u):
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


def state_for(u):
    out = _state_base(u)
    clanlogic.add_state(u, out)
    conquest.add_state(u, out)
    ob = u.get("oblast")
    out["oblast"] = ob if ob in GRID else None
    if ob in GRID:
        name = next(r["name"] for r in REGIONS if r["id"] == ob)
        out["region"] = {"id": ob, "name": name, **GRID[ob], "own": own_rle(ob)}
    else:
        out["regions"] = REGIONS
    return out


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
                conquest.tick()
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
    elif path == "/api/oblast":
        if u.get("oblast"):
            raise ApiError("Область уже обрано, змінити її не можна")
        if d.get("id") not in GRID:
            raise ApiError("Обери область зі списку")
        u["oblast"] = d["id"]
        put(f"user:{u['id']}", u)
    elif path == "/api/war/start":
        conquest.start(u)
    elif path == "/api/war/hit":
        conquest.hit(u, d)
    elif path.startswith("/api/clan/"):
        clanlogic.handle(path.rsplit("/", 1)[1], u, d)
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
