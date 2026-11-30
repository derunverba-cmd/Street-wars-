# -*- coding: utf-8 -*-
# regions.py: області України. Маски беруться зі справжніх контурів (regions_data.py).
# Крим у наданому файлі відсутній, тому його контур тимчасово наближений (CRIMEA).
import math

from regions_data import DATA

GRID_SIZE = 64   # довша сторона області = 64 клітинки
CRIMEA = "33.60,46.15 34.40,46.10 34.90,45.75 35.55,45.30 36.60,45.40 36.35,45.05 35.40,44.95 34.95,44.85 34.20,44.50 33.75,44.38 33.45,44.55 33.40,45.00 32.55,45.35 33.20,45.85"

NAMES = {
    "vinnytsia": "Вінницька область",
    "volyn": "Волинська область",
    "dnipro": "Дніпропетровська область",
    "donetsk": "Донецька область",
    "zhytomyr": "Житомирська область",
    "zakarpattia": "Закарпатська область",
    "zaporizhzhia": "Запорізька область",
    "ivano": "Івано-Франківська область",
    "kyivobl": "Київська область",
    "kyivcity": "Київ (місто)",
    "kirovohrad": "Кіровоградська область",
    "crimea": "АР Крим",
    "luhansk": "Луганська область",
    "lviv": "Львівська область",
    "mykolaiv": "Миколаївська область",
    "odesa": "Одеська область",
    "poltava": "Полтавська область",
    "rivne": "Рівненська область",
    "sumy": "Сумська область",
    "ternopil": "Тернопільська область",
    "kharkiv": "Харківська область",
    "kherson": "Херсонська область",
    "khmelnytskyi": "Хмельницька область",
    "cherkasy": "Черкаська область",
    "chernivtsi": "Чернівецька область",
    "chernihiv": "Чернігівська область"
}


def _decode(runs):
    out, v = [], "0"
    for n in runs.split(","):
        out.append(v * int(n))
        v = "1" if v == "0" else "0"
    return "".join(out)


def _inside(x, y, poly):
    c, j = False, len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def _grid(poly):
    lon0, lon1 = min(p[0] for p in poly), max(p[0] for p in poly)
    lat0, lat1 = min(p[1] for p in poly), max(p[1] for p in poly)
    k = math.cos(math.radians((lat0 + lat1) / 2))
    wx, hy = (lon1 - lon0) * k, lat1 - lat0
    s = GRID_SIZE / max(wx, hy)
    w, h = max(1, round(wx * s)), max(1, round(hy * s))
    rows = []
    for j in range(h):
        lat = lat1 - (j + 0.5) / s
        rows.append("".join("1" if _inside(lon0 + (i + 0.5) / s / k, lat, poly) else "0" for i in range(w)))
    return {"w": w, "h": h, "mask": "".join(rows)}


GRID = {i: {"w": w, "h": h, "mask": _decode(r)} for i, (w, h, r) in DATA.items()}
GRID["crimea"] = _grid([tuple(map(float, p.split(","))) for p in CRIMEA.split()])
REGIONS = sorted(({"id": i, "name": NAMES[i]} for i in GRID), key=lambda r: r["name"])
