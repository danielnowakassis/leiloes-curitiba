"""Address -> (lat, lon) using OpenStreetMap Nominatim, restricted to Curitiba.

Results are cached in data/geocode_cache.json so each address is looked up once.
Nominatim policy: max 1 request/second, identify the app in the User-Agent.

Each listing gets `geo_precision`:
    "site"         coordinates came from the auction site itself
    "address"      street + number matched
    "street"       street matched (number unknown / not found)
    "neighborhood" only the bairro could be placed -> marker is approximate
    None           nothing found (listed in the sidebar, not on the map)
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

from sources.base import norm

CACHE = Path(__file__).resolve().parent / "data" / "geocode_cache.json"
URL = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "leiloes-curitiba-map/1.0 (personal, low-volume)"}
# Curitiba bounding box (lon_min, lat_max, lon_max, lat_min)
VIEWBOX = "-49.39,-25.34,-49.18,-25.65"
_last = [0.0]


def _load() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save(cache: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")


def _query(q: str, cache: dict):
    key = norm(q)
    if key in cache:
        return cache[key]
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    try:
        r = requests.get(URL, params={"q": q, "format": "jsonv2", "limit": 1, "countrycodes": "br",
                                      "viewbox": VIEWBOX, "bounded": 1},
                         headers=HEADERS, timeout=30)
        _last[0] = time.time()
        hit = r.json()[0] if r.status_code == 200 and r.json() else None
    except (requests.RequestException, ValueError):
        return None  # don't cache network failures
    res = [float(hit["lat"]), float(hit["lon"])] if hit else None
    cache[key] = res
    return res


_UNIT = re.compile(r"\b(apto?\.?|apartamento|ap\.?|unidade|unid\.?|bloco|bl\.?|torre|sala|loja|"
                   r"conj(unto)?\.?|cj\.?|box|vaga|casa|lote|qd|quadra|andar|pavimento)\b.*?(?=,|$)", re.I)


def clean_street(addr: str) -> tuple[str, str | None]:
    """'RUA X, N. 123 APTO 45 BL 2' -> ('Rua X 123', '123')"""
    a = re.sub(r"\s+", " ", addr or "").strip()
    a = re.sub(r"\b(n[º°o]?\.?|num\.?|numero|número)\s*(?=\d)", "", a, flags=re.I)
    a = _UNIT.sub("", a)
    a = re.sub(r"\b(curitiba|pr|parana|paraná|brasil)\b", "", a, flags=re.I)
    a = re.sub(r"\bcep:?\s*[\d.-]+", "", a, flags=re.I)
    parts = [p.strip(" -") for p in a.split(",") if p.strip(" -")]
    street = parts[0] if parts else ""
    num = None
    m = re.search(r"\b(\d{1,5})\b", " ".join(parts[:2]))
    if m:
        num = m.group(1)
    if num and num not in street:
        street = f"{street} {num}"
    return street, num


def geocode_all(listings: list[dict]) -> None:
    cache = _load()
    todo = [l for l in listings if not (l.get("lat") and l.get("lon"))]
    for l in listings:
        if l.get("lat") and l.get("lon"):
            l["geo_precision"] = "site"
    for i, l in enumerate(todo, 1):
        street, num = clean_street(l.get("address") or "")
        nb = l.get("neighborhood")
        tries = []
        if street:
            if nb:
                tries.append((f"{street}, {nb}, Curitiba, PR", "address" if num else "street"))
            tries.append((f"{street}, Curitiba, PR", "address" if num else "street"))
            if num:
                bare = re.sub(r"\s*\d+$", "", street)
                tries.append((f"{bare}, Curitiba, PR", "street"))
        if nb:
            tries.append((f"{nb}, Curitiba, PR", "neighborhood"))
        l["geo_precision"] = None
        for q, prec in tries:
            res = _query(q, cache)
            if res:
                l["lat"], l["lon"], l["geo_precision"] = res[0], res[1], prec
                break
        if i % 10 == 0:
            _save(cache)
            print(f"   geocoded {i}/{len(todo)}")
    _save(cache)
