# -*- coding: utf-8 -*-
# clanlogic.py: клани (створення, стартова клітинка, запрошення, вступ).
from collections import Counter

from core import *  # noqa: F401,F403
from regions import GRID, REGIONS

MAX_MEMBERS = 50
COLORS = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4",
          "#46f0f0", "#f032e6", "#bcf60c", "#fabebe", "#008080", "#e6beff"]
_username = [None]


def _oblast_name(oid):
    return next(r["name"] for r in REGIONS if r["id"] == oid)


def link(cid):
    if _username[0] is None:
        try:
            _username[0] = bot.get_me().username
        except Exception:
            return None
    return f"https://t.me/{_username[0]}?start=clan_{cid}"


def view(c):
    return {"id": c["id"], "name": c["name"], "color": c["color"], "start": c["start"],
            "members": len(c["members"]), "owner": c["owner"]}


def add_state(u, out):
    ob, c = u.get("oblast"), clans.get(u.get("clan"))
    out["clan"] = {**view(c), "mine_owner": c["owner"] == u["id"], "link": link(c["id"])} if c else None
    inv = clans.get(u.get("invite"))
    out["invite"] = ({"id": inv["id"], "name": inv["name"], "oblast": _oblast_name(inv["oblast"]),
                      "ok": inv["oblast"] == ob} if inv and not c else None)
    cnt = Counter(own_get(ob)) if ob else {}
    out["clans"] = [{**view(x), "cells": cnt.get(x["id"], 0)} for x in clans.values() if x["oblast"] == ob] if ob else []


def set_invite(u, cid):
    """Гравець відкрив посилання-запрошення: запам'ятовуємо, поки він не вступить або відхилить."""
    if cid in clans and not u.get("clan"):
        u["invite"] = cid
        put(f"user:{u['id']}", u)


def create(u, d):
    if not u.get("oblast"):
        raise ApiError("Спершу обери область")
    if u.get("clan"):
        raise ApiError("Ти вже в клані")
    name = " ".join(str(d.get("name", "")).split())
    if not 2 <= len(name) <= 20:
        raise ApiError("Назва клану: від 2 до 20 символів")
    if any(c["name"].lower() == name.lower() for c in clans.values()):
        raise ApiError("Клан з такою назвою вже є")
    cid = max(clans, default=0) + 1
    c = {"id": cid, "name": name, "oblast": u["oblast"], "owner": u["id"], "members": [u["id"]],
         "color": COLORS[cid % len(COLORS)], "start": None}
    clans[cid] = c
    u["clan"] = cid
    u.pop("invite", None)
    put(f"clan:{cid}", c)
    put(f"user:{u['id']}", u)


def start(u, d):
    c = clans.get(u.get("clan"))
    if not c or c["owner"] != u["id"]:
        raise ApiError("Стартову клітинку обирає засновник клану")
    if c["start"]:
        raise ApiError("Стартову клітинку вже закріплено")
    try:
        x, y = int(d["x"]), int(d["y"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("Торкнись клітинки на карті")
    g = GRID[c["oblast"]]
    if not (0 <= x < g["w"] and 0 <= y < g["h"]) or g["mask"][y * g["w"] + x] != "1":
        raise ApiError("Обери клітинку всередині області")
    if own_get(c["oblast"])[y * g["w"] + x] or any(o["oblast"] == c["oblast"] and o["start"] == [x, y] for o in clans.values()):
        raise ApiError("Цю клітинку вже зайнято іншим кланом")
    c["start"] = [x, y]
    own_get(c["oblast"])[y * g["w"] + x] = c["id"]
    own_save(c["oblast"])
    put(f"clan:{c['id']}", c)


def join(u, d):
    c = clans.get(d.get("id"))
    if not c:
        raise ApiError("Такого клану немає")
    if u.get("clan"):
        raise ApiError("Ти вже в клані")
    if u.get("oblast") != c["oblast"]:
        raise ApiError("Цей клан з іншої області")
    if len(c["members"]) >= MAX_MEMBERS:
        raise ApiError("У клані немає місця")
    c["members"].append(u["id"])
    u["clan"] = c["id"]
    u.pop("invite", None)
    put(f"clan:{c['id']}", c)
    put(f"user:{u['id']}", u)


def decline(u, d):
    u.pop("invite", None)
    put(f"user:{u['id']}", u)


def handle(action, u, d):
    fn = {"create": create, "start": start, "join": join, "decline": decline}.get(action)
    if not fn:
        raise ApiError("Невідома дія")
    fn(u, d)
