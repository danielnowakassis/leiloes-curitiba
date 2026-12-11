"""Biasi Leilões — https://www.biasileiloes.com.br/

The property search (/imoveis/<uf>/<cidade>/<bairro>/<segmento>) loads its cards from
GET /Sale/LotListSearch?buscaImovel=true&estado=pr&cidade=...  (HTML fragment whose
#leilao-lista-lote carries total/limit; start/limit paging). We list all of PR (it is
small) and keep cards whose title — 'Tipo - Bairro - Cidade/UF' — is a Curitiba apartment,
then read each detail page for street address, lat/long, praça dates, area and description.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import (SourceError, br_date_to_iso, get, is_apartment, is_curitiba,
                   make_listing, norm, parse_area, parse_brl, session)

SOURCE = "Biasi Leilões"
BASE = "https://www.biasileiloes.com.br"
LIMIT = 48


def _txt(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def _is_apt(*texts: str | None) -> bool:
    # base.is_apartment misses 'Ap. 304' (its pattern needs a word char right after "ap.")
    return is_apartment(*texts) or any(
        re.search(r"\bap(?:to|t)?\.?\s*(?:n[º°o.]*\s*)?\d", norm(t)) for t in texts if t)


def _city(title: str | None) -> str | None:
    """'Apartamento - Contorno - Ponta Grossa/PR' / 'Casa no X em Carlópolis/PR' -> city."""
    if not title:
        return None
    m = re.search(r"([^-,]+?)\s*/\s*[A-Z]{2}\s*$", title.strip())
    return re.split(r"\s+em\s+", m.group(1).strip())[-1].strip() if m else None


def _list_page(s, start: int):
    params = {"buscaImovel": "true", "estado": "pr", "cidade": "todas-as-cidades",
              "bairro": "todos-os-bairros", "segmento": "todos-os-segmentos",
              "start": start, "limit": LIMIT}
    r = get(s, f"{BASE}/Sale/LotListSearch", params=params,
            headers={"X-Requested-With": "XMLHttpRequest"})
    soup = BeautifulSoup(r.text, "lxml")
    box = soup.select_one("#leilao-lista-lote")
    total = int(box.get("total") or 0) if box else 0
    cards = []
    for a in soup.select("a.leilao-lote[href^='/lotes/']"):
        try:
            m = re.search(r"/lotes/(\d+)", a["href"])
            title = _txt(a.select_one(".card-title"))
            img = a.select_one("img.card-img-cover")
            c = {
                "id": a.get("data-id") or (m.group(1) if m else a["href"]),
                "url": BASE + a["href"], "title": title,
                "external_url": (a.get("url") or "").strip() or None,
                "image": img.get("src") if img else None,
                "lot": _txt(a.select_one(".card-label")) or None,
                "status": _txt(a.select_one(".label-md")) or None,
            }
            lot_txt = _txt(a.select_one(".card-lot"))
            m1 = re.search(r"1\s*[º°o]\s*Leil[ãa]o:?\s*(R\$\s*[\d.,]+)", lot_txt)
            m2 = re.search(r"2\s*[º°o]\s*Leil[ãa]o:?\s*(R\$\s*[\d.,]+)", lot_txt)
            mv = re.search(r"(?:Valor|Lance)\s+(?:Inicial|M[íi]nimo|Atual)[^R]*(R\$\s*[\d.,]+)", lot_txt)
            c["first_price"] = parse_brl(m1.group(1)) if m1 else None
            c["second_price"] = parse_brl(m2.group(1)) if m2 else None
            c["price"] = parse_brl(mv.group(1)) if mv else None
            cards.append(c)
        except Exception:
            continue
    return cards, total


_AREA_RES = [
    r"[áa]rea (?:constru[íi]da |real )?privativa(?: real| total)?(?:\s*\([^)]*\))?\s*(?:de\s*)?:?\s*([\d.,]+\s*m(?:²|2))",
    r"([\d.,]+\s*m(?:²|2))\s*(?:de )?[áa]rea (?:real )?privativa",
    r"[áa]rea [úu]til(?:\s*\([^)]*\))?\s*(?:de\s*)?:?\s*([\d.,]+\s*m(?:²|2))",
    r"[áa]rea (?:total|constru[íi]da)(?: real)?(?: da unidade)?(?:\s*\([^)]*\))?\s*(?:de\s*)?:?\s*([\d.,]+\s*m(?:²|2))",
]
_BED_RES = [r"(?:dormit[óo]rios?|quartos?)\s*:\s*(\d+)",
            r"(\d+|um|uma|dois|duas|tr[êe]s|quatro)\s*\(?\d*\)?\s*(?:dormit[óo]rios?|quartos?|dorms?\.?)\b"]
_PARK_RES = [r"vagas?(?: de garagem)?\s*:\s*(\d+)",
             r"(\d+|uma|duas|tr[êe]s)\s*\(?\d*\)?\s*vagas?\b"]
_WORDNUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4}
_APPR_RE = r"(?:valor (?:de )?avalia(?:[çc][ãa]o|do)|avaliado em|avalia[çc][ãa]o)[^R\d]{0,40}(R\$\s*[\d.,]+)"


def _num(g: str) -> int | None:
    g = norm(g)
    return int(g) if g.isdigit() else _WORDNUM.get(g)


def _detail(s, url: str) -> dict:
    r = get(s, url)
    soup = BeautifulSoup(r.text, "lxml")
    d: dict = {"title": _txt(soup.select_one("h1.lot-title"))}
    sub = _txt(soup.select_one(".lot-subtitle"))
    d["subtitle"] = sub
    # 'Tipo - Bairro - Cidade/PR. Rua X, 2425, Bairro, Cidade/PR. Lance mínimo ...'
    m = re.search(r"/[A-Z]{2}\.\s*(.+?/[A-Z]{2})\.", sub)
    d["address"] = m.group(1).strip() if m else None
    for key, inp in (("lat", "lat"), ("lon", "long")):
        el = soup.select_one(f"input#{inp}")
        try:
            v = float(el["value"].replace(",", ".")) if el and el.get("value") else None
            d[key] = v if v and abs(v) > 0.001 else None
        except ValueError:
            d[key] = None
    for p in soup.select("p.h4"):
        t = _txt(p)
        if re.search(r"2\s*[º°o]\s*Leil", t):
            d["second_date"] = br_date_to_iso(t)
        elif re.search(r"(1\s*[º°o]\s*)?Leil[ãa]o|Venda|Data", t) and "first_date" not in d:
            d["first_date"] = br_date_to_iso(t)
    st = soup.select_one(".big-label")
    d["status"] = _txt(st) or None
    d["occupancy"] = _txt(soup.select_one(".situacao-label")) or None
    bc = soup.select("ol.breadcrumb li a")
    d["auction"] = _txt(bc[1]).lstrip("> ").strip() if len(bc) > 1 else None
    seller = soup.select_one("img.height50")
    d["seller"] = (seller.get("alt") or "").replace("Logo de ", "") if seller else None
    desc_el = soup.select_one("div.panel-body.col-md-6")
    desc = _txt(desc_el)
    d["description"] = desc or None
    # Santander-style lots carry 'Endereço Completo <br> RUA X, 1952, APTO 505, ..., Cidade, PR, CEP'
    if desc_el:
        m = re.search(r"Endere[çc]o Completo\s*\|\s*([^|]{8,300})", desc_el.get_text(" | ", strip=True))
        if m:
            d["full_address"] = re.sub(r"\s+", " ", m.group(1)).strip()
    m = re.search(r"Lance Inicial\s*-?\s*(R\$\s*[\d.,]+)", _txt(soup.select_one(".col-lg-4")) or "")
    d["current_min"] = parse_brl(m.group(1)) if m else None
    d["area_m2"] = d["bedrooms"] = d["parking"] = None
    for rx in _AREA_RES:
        mm = re.search(rx, desc, re.I)
        if mm and parse_area(mm.group(1)):
            d["area_m2"] = parse_area(mm.group(1))
            break
    for rx in _BED_RES:
        mm = re.search(rx, desc, re.I)
        if mm and _num(mm.group(1)):
            d["bedrooms"] = _num(mm.group(1))
            break
    for rx in _PARK_RES:
        mm = re.search(rx, desc, re.I)
        if mm and _num(mm.group(1)) is not None:
            d["parking"] = _num(mm.group(1))
            break
    mm = re.search(_APPR_RE, desc, re.I)
    d["appraisal"] = parse_brl(mm.group(1)) if mm else None
    return d


def _neighborhood(title: str | None, address: str | None) -> str | None:
    # title 'Apartamento - Contorno - Ponta Grossa/PR'
    if title:
        parts = [p.strip() for p in title.split(" - ")]
        if len(parts) >= 3:
            return parts[-2]
    # address 'Rua X, 2425, Bairro, Curitiba/PR'
    if address:
        parts = [p.strip() for p in address.split(",")]
        if len(parts) >= 3 and not re.match(r"^\d", parts[-2]):
            return parts[-2]
    return None


def _modality(*texts: str | None) -> str | None:
    t = norm(" ".join(x for x in texts if x))
    if "venda direta" in t:
        return "Venda Direta"
    if re.search(r"9\.?514|alienacao fiduciaria|extrajudicial|consolidad", t):
        return "Extrajudicial"
    if re.search(r"judicial|\bvara\b|processo n", t):
        return "Judicial"
    if re.search(r"\bbanco\b|santander|itau|bradesco|creditas|rodobens|sicoob", t):
        return "Extrajudicial"
    return None


def fetch() -> list[dict]:
    s = session()
    cards, total = _list_page(s, 0)  # SourceError propagates if the site is down
    start = LIMIT
    while start < total and start < 5000:
        try:
            page, _ = _list_page(s, start)
        except SourceError:
            break
        if not page:
            break
        cards.extend(page)
        start += LIMIT

    out, seen = [], set()
    for c in cards:
        if c["id"] in seen:
            continue
        seen.add(c["id"])
        city = _city(c["title"])
        if city is not None and norm(city) != "curitiba":
            continue
        if not _is_apt(c["title"]):
            # titles always lead with the type ('Casa - ...', 'Terreno - ...'); only
            # odd generic ones ('Imóvel no ...') are worth a detail fetch
            if re.match(r"\s*(casa|sobrado|terreno|lote|sala|loja|galp|pr[ée]dio|im[óo]vel (rural|comercial)|fazenda|ch[áa]cara|s[íi]tio|[áa]rea|\d+\s+terrenos)",
                        norm(c["title"])):
                continue
        try:
            d = _detail(s, c["url"])
        except Exception:
            d = {}
        if not _is_apt(c["title"], d.get("title")) and not (
                re.match(r"\s*im[óo]vel\b", norm(c["title"])) and _is_apt(d.get("description"))):
            continue
        if not is_curitiba(_city(d.get("title")) or "", city or "", d.get("address")):
            continue
        addr = d.get("full_address") or d.get("address")
        if not addr:
            nb = _neighborhood(c["title"], None)
            addr = f"{nb}, Curitiba - PR" if nb else None
        price = d.get("current_min") or c.get("price")
        out.append(make_listing(
            source=SOURCE, url=c["url"], id=f"biasi-{c['id']}", title=d.get("title") or c["title"],
            address=addr, neighborhood=_neighborhood(c["title"], d.get("address")),
            area_m2=d.get("area_m2"), bedrooms=d.get("bedrooms"), parking=d.get("parking"),
            appraisal=d.get("appraisal"), price=price,
            first_date=d.get("first_date"), first_price=c.get("first_price") or (
                None if c.get("second_price") else c.get("price")),
            second_date=d.get("second_date"), second_price=c.get("second_price"),
            modality=_modality(d.get("auction"), d.get("description"), d.get("seller")),
            status=d.get("status") or c.get("status"),
            image=c.get("image"), lat=d.get("lat"), lon=d.get("lon"),
            extra={k: v for k, v in {
                "auction": d.get("auction"), "seller": d.get("seller"),
                "occupancy": d.get("occupancy"), "lot": c.get("lot"),
                "external_url": c.get("external_url"),
            }.items() if v},
        ))
    return out
