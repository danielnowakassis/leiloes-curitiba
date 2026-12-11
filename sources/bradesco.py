"""Vitrine Bradesco (vitrinebradesco.com.br) - React SPA backed by a public JSON API.

API (found in the JS bundle, axios baseURL https://api.vitrinebradesco.com.br):
  GET /v1/cities?by_state=PR          -> [{id, state, name}]  (Curitiba = 6015)
  GET /v1/auctions?page=N&type=realstate&city=<id>   -> {data:[...], total_pages, total_auctions}
  GET /v1/auctions/<guid>             -> detail incl. 'url' (auctioneer page) and 'address'
Listings are aggregated from partner auctioneers (Pestana, VIP, etc.); bidding happens on
the auctioneer's site (detail 'url').
"""
from __future__ import annotations

import re

from .base import (SourceError, get, is_apartment, is_curitiba, make_listing,
                   parse_area, session)

SOURCE = "Vitrine Bradesco"
API = "https://api.vitrinebradesco.com.br"
SITE = "https://vitrinebradesco.com.br"
CURITIBA_ID_FALLBACK = 6015

MODALITY = {
    "alienacao-fiduciaria": "Extrajudicial",
    "convencional": "Extrajudicial",  # bank-owned property, single-round auction
    "judicial": "Judicial",
}


def _iso(ts: str | None) -> str | None:
    # API timestamps end in 'Z' but appear to hold the auctioneer's local wall-clock
    # time (09:00/10:00 sessions), so the value is kept as-is without TZ conversion.
    if not ts:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", ts)
    return f"{m.group(1)}T{m.group(2)}" if m else ts[:10]


def _curitiba_id(s) -> int:
    try:
        cities = get(s, f"{API}/v1/cities", params={"by_state": "PR"}).json()
        for c in cities:
            if c.get("state") == "PR" and (c.get("name") or "").strip().lower() == "curitiba":
                return int(c["id"])
    except (SourceError, ValueError, KeyError):
        pass
    return CURITIBA_ID_FALLBACK


def _bedrooms(text: str) -> int | None:
    m = re.search(r"(\d+)\s*(?:dormit|quarto|dorm\.)", text or "", re.I)
    return int(m.group(1)) if m else None


def _area(text: str) -> float | None:
    m = re.search(r"[áa]rea\s+privativa[^:]*:\s*([\d.,]+)\s*m", text or "", re.I)
    if m:
        return parse_area(m.group(1) + "m2")
    return parse_area(text)


def fetch() -> list[dict]:
    s = session()
    s.headers.update({"Origin": SITE, "Referer": SITE + "/", "Accept": "application/json"})
    city_id = _curitiba_id(s)

    raw: list[dict] = []
    page, total_pages = 1, 1
    while page <= total_pages and page <= 50:
        r = get(s, f"{API}/v1/auctions", params={"page": page, "type": "realstate", "city": city_id})
        try:
            js = r.json()
        except ValueError as e:
            raise SourceError(f"bradesco: bad JSON: {e}")
        raw.extend(js.get("data") or [])
        total_pages = int(js.get("total_pages") or 0)
        page += 1

    out = []
    for a in raw:
        try:
            name = a.get("name") or ""
            if not is_curitiba(a.get("city"), name):
                continue
            if not (a.get("category") == "Apartamento" or is_apartment(a.get("category"), name)):
                continue
            guid = a["guid"]
            detail = {}
            try:
                detail = get(s, f"{API}/v1/auctions/{guid}", pause=0.5).json()
            except (SourceError, ValueError):
                pass
            desc = detail.get("description") or a.get("description") or ""
            # description starts with "Rua X, 123 - complemento - Bairro. Área ..."
            hood = a.get("neighborhood")
            street = desc.split(" - ")[0].strip() if desc else ""
            if street and re.search(r"\d", street) and len(street) < 120:
                addr = f"{street} - {hood}" if hood else street
            else:
                addr = detail.get("address") or None
            imgs = a.get("images") or []
            v1, v2 = a.get("min_auction_value_1"), a.get("min_auction_value_2")
            out.append(make_listing(
                source=SOURCE,
                id=guid,
                url=f"{SITE}/auctions/{a.get('slug') or guid}",
                title=name,
                address=addr,
                neighborhood=hood,
                area_m2=_area(desc),
                bedrooms=_bedrooms(desc),
                price=a.get("price") or v2 or v1,
                first_date=_iso(a.get("date_auction_1") or a.get("auction_date")),
                first_price=v1 or (a.get("price") if not v2 else None),
                second_date=_iso(a.get("date_auction_2")),
                second_price=v2,
                modality=MODALITY.get(a.get("realstate_auction_type") or "",
                                      a.get("realstate_auction_type")),
                status="Ocupado" if re.search(r"\bocupado\b", desc, re.I) else
                       ("Desocupado" if re.search(r"\bdesocupado\b", desc, re.I) else None),
                image=imgs[0] if imgs else None,
                extra={
                    "auctioneer": (a.get("auctioneer") or {}).get("name"),
                    "auctioneer_url": detail.get("url"),
                    "auction_type": a.get("realstate_auction_type"),
                    "auction_location": detail.get("auction_location"),
                    "description": desc,
                },
            ))
        except Exception:  # noqa: BLE001 - skip broken card
            continue
    return out
