"""Mega Leilões — https://www.megaleiloes.com.br/

The site has a server-rendered category page per city:
    /imoveis/apartamentos/pr/curitiba?pagina=N
Cards give title, dates, prices; the detail page gives the street address
("Localização") and the appraisal ("Valor de Avaliação").
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import (SourceError, br_date_to_iso, get, is_apartment, is_curitiba,
                   make_listing, parse_area, parse_brl, session)

SOURCE = "Mega Leilões"
LIST_URL = "https://www.megaleiloes.com.br/imoveis/apartamentos/pr/curitiba"
MAX_PAGES = 30


def _text(el) -> str | None:
    return el.get_text(" ", strip=True) if el else None


def _detail(s, url: str) -> dict:
    out = {}
    try:
        soup = BeautifulSoup(get(s, url).text, "lxml")
    except SourceError:
        return out
    out["address"] = _text(soup.select_one(".locality .value"))
    out["appraisal"] = parse_brl(_text(soup.select_one(".rating-value .value")))
    desc = soup.get_text(" ", strip=True)
    m = re.search(r"\b(\d|um|uma|dois|duas|tr[eê]s|quatro)\s+(quartos|dormit[oó]rios)", desc, re.I)
    if m:
        words = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3, "quatro": 4}
        g = m.group(1).lower()
        out["bedrooms"] = int(g) if g.isdigit() else words.get(g)
    return out


def fetch() -> list[dict]:
    s = session()
    seen: set[str] = set()
    results: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        r = get(s, LIST_URL, params={"pagina": page} if page > 1 else None)
        soup = BeautifulSoup(r.text, "lxml")
        cards = soup.select("div.card")
        new = 0
        for c in cards:
            try:
                a = c.select_one("a.card-title")
                if not a:
                    continue
                url = a["href"].split("?")[0]
                code = _text(c.select_one(".card-number")) or url
                if code in seen:
                    continue
                seen.add(code)
                new += 1
                title = _text(a)
                locality = _text(c.select_one(".card-locality"))
                if not (is_apartment(title) and is_curitiba(title, locality)):
                    continue
                first = c.select_one(".instance.first")
                second = [i for i in c.select(".instance") if "first" not in i.get("class", [])]
                second = second[0] if second else None
                nb = None
                parts = [p.strip() for p in title.split(" - ")]
                if len(parts) >= 4:  # "Apartamento 42 m² - Ganchinho - Curitiba - PR"
                    nb = parts[-3]
                img = c.select_one(".card-image")
                d = _detail(s, url)
                results.append(make_listing(
                    source=SOURCE, id=f"mega-{code}", url=url, title=title,
                    address=d.get("address"), neighborhood=nb,
                    area_m2=parse_area(title), bedrooms=d.get("bedrooms"),
                    appraisal=d.get("appraisal"),
                    price=parse_brl(_text(c.select_one(".card-price"))),
                    first_date=br_date_to_iso(_text(first)) if first else None,
                    first_price=parse_brl(_text(first.select_one(".card-instance-value"))) if first else None,
                    second_date=br_date_to_iso(_text(second)) if second else None,
                    second_price=parse_brl(_text(second.select_one(".card-instance-value"))) if second else None,
                    modality=_text(c.select_one(".card-instance-title a")),
                    status=_text(c.select_one(".card-status")),
                    image=img.get("data-bg") if img else None,
                ))
            except Exception:  # one bad card never kills the run
                continue
        if new == 0:
            break
    return results
