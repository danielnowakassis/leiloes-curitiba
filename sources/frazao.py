"""Frazão Leilões — https://www.frazaoleiloes.com.br/

The search page (/sale/searchLot) loads its cards via GET /Sale/SearchLotResult (HTML
fragment, `total="N"` attribute, start/limit paging). We query uf=PR (the cidade filter is
exact-match and the tipo filter is ignored server-side), keep apartment cards, then fetch
each candidate's detail page for the full address, lat/long, area and the city check.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import (SourceError, br_date_to_iso, get, is_apartment, is_curitiba,
                   make_listing, norm, parse_area, parse_brl, session)

SOURCE = "Frazão Leilões"
BASE = "https://www.frazaoleiloes.com.br"
LIMIT = 50


def _txt(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def _txt_sep(el) -> str:
    return re.sub(r"[ \t\r\n]+", " ", el.get_text(" | ", strip=True)) if el else ""


def _city(*texts: str | None) -> str | None:
    """City from Frazão's formats: title '..., Curitiba PR', subtitle '..., Curitiba, PR'."""
    for t in texts:
        if not t:
            continue
        t = t.strip().rstrip(".")
        m = (re.search(r",\s*([^,|]+?)\s*(?:/|-|,)?\s*PR(?:\s*,\s*[\d-]+)?\s*$", t)
             or re.search(r"([^,|/]+?)\s*/\s*PR\b", t))
        if m:
            return m.group(1).strip()
    return None


def _search(s, start: int):
    params = {
        "uf": "PR", "start": start, "limit": LIMIT, "page": start // LIMIT + 1,
        "loteAtivo": "true", "ExibirInternosPrimeiro": "true",
    }
    r = get(s, f"{BASE}/Sale/SearchLotResult", params=params,
            headers={"X-Requested-With": "XMLHttpRequest"})
    m = re.search(r'total="(\d+)"', r.text)
    return r.text, int(m.group(1)) if m else 0


def _parse_dates(block) -> dict:
    """inf-leilao-calendar: 'Leilão: dd/mm/yyyy às 11h00 R$ x' or '1º Leilão: ... 2º Leilão: ...'."""
    out = {}
    if not block:
        return out
    for div in block.find_all("div", recursive=False):
        t = _txt(div)
        if not re.search(r"\d{2}/\d{2}/\d{4}", t):
            continue
        date = br_date_to_iso(t)
        price_el = div.find(class_="price-line")
        price = parse_brl(_txt(price_el)) if price_el else None
        if re.search(r"2\s*[º°o]", t):
            out["second_date"], out["second_price"] = date, price
        else:
            out["first_date"], out["first_price"] = date, price
    return out


def _parse_cards(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    cards = []
    for card in soup.select("#card-lote"):
        try:
            a = card.select_one("a.item-photo[href^='/lote/']") or card.select_one("a[href^='/lote/']")
            if not a:
                continue
            href = a["href"]
            lot_id = a.get("data-lote-id") or re.search(r"/lote/(\d+)", href).group(1)
            title_el = card.select_one(".lot-title-cap b")
            title = (title_el.get("title") or _txt(title_el)) if title_el else ""
            img = card.select_one(".photo-lot img")
            status_el = card.select_one("span.label-md")
            lotno = card.select_one("#number-lot")
            cards.append({
                "id": lot_id, "url": BASE + href, "title": title.strip(),
                "tipo": a.get("data-tipo") or "", "addr": (a.get("data-addr") or "").strip(),
                "external_url": (a.get("url") or "").strip() or None,
                "image": img.get("src") if img else None,
                "status": _txt(status_el).title() if status_el else None,
                "lot_number": _txt(lotno) if lotno else None,
                **_parse_dates(card.select_one(".inf-leilao-calendar")),
            })
        except Exception:
            continue
    return cards


_AREA_RES = [
    r"[áa]rea (?:privativa|[úu]til)(?:\s*\([^)]*\))?\s*:?\s*([\d.,]+\s*m(?:²|2))",
    r"([\d.,]+\s*m(?:²|2))\s*(?:de )?[áa]rea (?:privativa|[úu]til)",
    r"[áa]rea (?:total|constru[íi]da)(?:\s*\([^)]*\))?\s*:?\s*([\d.,]+\s*m(?:²|2))",
    r"([\d.,]+\s*m(?:²|2))\s*(?:de )?[áa]rea (?:total|constru[íi]da)",
]
_BED_RES = [r"(?:dormit[óo]rios?|quartos?)\s*:\s*(\d+)", r"(\d+)\s*(?:dormit[óo]rios?|quartos?|dorms?\b)"]
_PARK_RES = [r"vagas?(?: de garagem)?\s*:\s*(\d+)", r"(\d+|uma|duas|tr[êe]s)\s*vagas?"]
_APPR_RE = r"(?:valor (?:de )?avalia(?:[çc][ãa]o|do)|avaliado em|avalia[çc][ãa]o)[^R\d]{0,40}(R\$\s*[\d.,]+)"
_WORDNUM = {"uma": 1, "duas": 2, "tres": 3, "três": 3}


def _detail(s, url: str) -> dict:
    r = get(s, url)
    soup = BeautifulSoup(r.text, "lxml")
    d: dict = {}
    h1 = soup.select_one("h1.lot-title")
    d["title"] = _txt(h1)
    sub = soup.select_one("h2.lot-subtitle")
    d["subtitle"] = _txt(sub)
    desc_el = soup.select_one(".col-lg-8 .card")
    desc = _txt(desc_el)
    d["description"] = desc
    for key, inp in (("lat", "lat"), ("lon", "long")):
        el = soup.select_one(f"input#{inp}")
        try:
            v = float(el["value"].replace(",", ".")) if el and el.get("value") else None
            d[key] = v if v and abs(v) > 0.001 else None
        except ValueError:
            d[key] = None
    st = soup.select_one(".auction-status")
    d["status"] = _txt(st) or None
    bc = soup.select(".breadcrumb-frazao li a")
    d["auction"] = _txt(bc[1]) if len(bc) > 1 else ""
    occ = soup.find(string=re.compile(r"Im[óo]vel (Ocupado|Desocupado)", re.I))
    d["occupancy"] = occ.strip() if occ else None
    og = soup.select_one('meta[property="og:image"]')
    d["image"] = og.get("content") if og else None

    # Address: description paragraph that looks like "Rua X, nº N, ..., Bairro Y, Curitiba/PR."
    full_addr = None
    if desc_el:
        for p in desc_el.find_all("p"):
            t = _txt(p)
            t = re.sub(r"^endere[çc]o:\s*", "", t, flags=re.I)
            if re.match(r"(rua|r\.|avenida|av\.?|alameda|al\.|travessa|rodovia|pra[çc]a|estrada|linha)\b",
                        t, re.I) and len(t) < 300:
                full_addr = t.rstrip(".")
                break
    if not full_addr:
        m = re.search(r"Endere[çc]o(?: Completo)?:?\s*\|?\s*([^|]{8,250})", _txt_sep(desc_el))
        if m:
            full_addr = m.group(1).strip().rstrip(".")
    d["full_address"] = full_addr
    nb = None
    for src in (full_addr or "", desc):
        m = re.search(r"\bbairro\s+(?:do |da |de )?([A-ZÀ-Úa-zà-ú0-9' .-]+?)(?:[,.;\-–]| curitiba|$)", src, re.I)
        if m:
            nb = m.group(1).strip().title()
            break
    if not nb and full_addr:
        # Santander-style 'Rua X, 68, Apto 1, Bairro, Cidade, PR, CEP'
        parts = [p.strip() for p in full_addr.split(",")]
        for i, part in enumerate(parts):
            if norm(part) == "curitiba" and i >= 2 and not re.match(r"^\d", parts[i - 1]):
                nb = parts[i - 1]
                break
    d["neighborhood"] = nb
    d["area_m2"] = d["bedrooms"] = d["parking"] = None
    for rx in _AREA_RES:
        m = re.search(rx, desc, re.I)
        if m and parse_area(m.group(1)):
            d["area_m2"] = parse_area(m.group(1))
            break
    for rx in _BED_RES:
        m = re.search(rx, desc, re.I)
        if m:
            d["bedrooms"] = int(m.group(1))
            break
    for rx in _PARK_RES:
        m = re.search(rx, desc, re.I)
        if m:
            g = norm(m.group(1))
            d["parking"] = int(g) if g.isdigit() else _WORDNUM.get(g)
            break
    m = re.search(_APPR_RE, desc, re.I)
    d["appraisal"] = parse_brl(m.group(1)) if m else None
    return d


def _modality(*texts: str) -> str:
    t = norm(" ".join(x for x in texts if x))
    if "venda direta" in t:
        return "Venda Direta"
    if re.search(r"(?<!extra)judicial", t) and "extrajudicial" not in t:
        return "Judicial"
    return "Extrajudicial"


def fetch() -> list[dict]:
    s = session()
    try:
        html, total = _search(s, 0)
    except SourceError:
        raise
    cards = _parse_cards(html)
    start = LIMIT
    while start < total and start < 2000:
        try:
            html, _ = _search(s, start)
        except SourceError:
            break
        page = _parse_cards(html)
        if not page:
            break
        cards.extend(page)
        start += LIMIT

    out, seen = [], set()
    for c in cards:
        if c["id"] in seen:
            continue
        seen.add(c["id"])
        if not (c["tipo"].lower() == "apartamento" or is_apartment(c["title"])):
            continue
        # cards from other cities are cheap to rule out; uncertain ones go to the detail page
        card_city = _city(c["title"])
        if card_city and norm(card_city) != "curitiba":
            continue
        try:
            d = _detail(s, c["url"])
        except Exception:
            d = {}
        city = _city(d.get("title"), c["title"], d.get("subtitle"), d.get("full_address"))
        if city is not None:
            if norm(city) != "curitiba":
                continue
        elif not is_curitiba(d.get("subtitle"), d.get("title"), c["title"]):
            continue
        title = d.get("title") or c["title"]
        address = d.get("full_address") or c["addr"] or d.get("subtitle")
        if address and not is_curitiba(address):
            address = f"{address}, Curitiba - PR"
        out.append(make_listing(
            source=SOURCE, url=c["url"], id=f"frazao-{c['id']}", title=title,
            address=address, neighborhood=d.get("neighborhood"),
            area_m2=d.get("area_m2"), bedrooms=d.get("bedrooms"), parking=d.get("parking"),
            appraisal=d.get("appraisal"),
            first_date=c.get("first_date"), first_price=c.get("first_price"),
            second_date=c.get("second_date"), second_price=c.get("second_price"),
            modality=_modality(d.get("auction", ""), d.get("description", "")[:300]),
            status=d.get("status") or c.get("status"),
            image=c.get("image") or d.get("image"),
            lat=d.get("lat"), lon=d.get("lon"),
            extra={k: v for k, v in {
                "auction": d.get("auction"), "occupancy": d.get("occupancy"),
                "lot": c.get("lot_number"), "card_address": c["addr"] or None,
                "external_url": c.get("external_url"),
            }.items() if v},
        ))
    return out
