"""Freitas Leiloeiro — https://www.freitasleiloeiro.com.br/

/Leiloes/Pesquisar loads its cards from GET /Leiloes/PesquisarLotes (HTML fragment,
PageNumber/TopRows paging, 'Nenhum lote localizado' when exhausted). Real-estate is
Categoria=2. /Leiloes/PesquisarLotesCidades?uf=PR lists the cities that currently have lots,
so we only query the Curitiba entry. Each card's detail page gives the full address, the
complete description, the property type and the map coordinates.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import (SourceError, get, is_apartment, is_curitiba, make_listing, norm,
                   parse_area, parse_brl, session)

SOURCE = "Freitas Leiloeiro"
BASE = "https://www.freitasleiloeiro.com.br"
TOP = 24
MAX_PAGES = 50


def _txt(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def _date(text: str | None) -> str | None:
    """'14/12/26 14:00' or '14/12/2026 14:00' -> ISO."""
    if not text:
        return None
    m = re.search(r"(\d{2})/(\d{2})/(\d{2,4})(?:\D+(\d{1,2})[:h](\d{2}))?", text)
    if not m:
        return None
    d, mo, y, h, mi = m.groups()
    if len(y) == 2:
        y = "20" + y
    iso = f"{y}-{mo}-{d}"
    return f"{iso}T{int(h):02d}:{mi}" if h else iso


def _curitiba_city_values(s) -> list[str]:
    r = get(s, f"{BASE}/Leiloes/PesquisarLotesCidades", params={"uf": "PR", "subTipoId": 0})
    try:
        rows = r.json()
    except ValueError as e:
        raise SourceError(f"PesquisarLotesCidades: not JSON ({e})")
    return [row["nome"] for row in rows if norm(row.get("nome")) == "curitiba"]


def _parse_cards(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for card in soup.select(".cardlote"):
        try:
            a = card.select_one("a[href*='LoteDetalhes']")
            if not a:
                continue
            href = a["href"]
            m = re.search(r"leilaoId=(\d+).*?loteNumero=(\d+)", href)
            if not m:
                continue
            leilao, lote = m.groups()
            img = a.find("img")
            c = {
                "leilao": leilao, "lote": lote,
                "url": f"{BASE}/Leiloes/LoteDetalhes?leilaoId={leilao}&loteNumero={lote}",
                "image": img.get("src") if img else None,
                "desc": _txt(card.select_one(".cardLote-descBens")),
                "city": _txt(card.select_one(".cardLote-details")) or None,
                "status": _txt(card.select_one(".cardLote-btn")) or None,
                "date": _date(_txt(card.select_one(".cardLote-data"))),
                "price": parse_brl(_txt(card.select_one(".cardLote-vlr"))),
                "price_label": _txt(card.select_one(".cardLote-lance")) or None,
            }
            # alienação fiduciária cards list 1º/2º leilão with their minimum bids
            af = card.select_one(".cardLote-details-af")
            if af:
                labels = af.select(".cardLote-details-af-leilao")
                values = af.select(".cardLote-details-af-valor")
                for lab, val in zip(labels, values):
                    lt = _txt(lab)
                    key = "second" if re.search(r"2\s*[º°o]", lt) else "first"
                    c[f"{key}_date"] = _date(lt)
                    c[f"{key}_price"] = parse_brl(_txt(val))
            out.append(c)
        except Exception:
            continue
    return out


def _search(s, cidade: str) -> list[dict]:
    cards = []
    for page in range(1, MAX_PAGES + 1):
        params = {"Nome": "", "Categoria": 2, "TipoLoteId": 0, "FaixaValor": 0,
                  "Estado": "PR", "Cidade": cidade, "ClienteSclId": 0,
                  "PageNumber": page, "TopRows": TOP}
        r = get(s, f"{BASE}/Leiloes/PesquisarLotes", params=params,
                headers={"X-Requested-With": "XMLHttpRequest"})
        if "Nenhum lote localizado" in r.text:
            break
        batch = _parse_cards(r.text)
        if not batch:
            break
        cards.extend(batch)
        if len(batch) < TOP:
            break
    return cards


_AREA_RES = [
    r"[áa]rea (?:real )?(?:priv(?:ativa)?\.?|[úu]til)(?:\s*\([^)]*\))?\s*(?:de\s*)?:?\s*([\d.,]+\s*m(?:²|2))",
    r"([\d.,]+\s*m(?:²|2))\s*(?:de )?[áa]rea (?:priv|[úu]til)",
    r"[áa]rea (?:total|constr(?:u[íi]da)?\.?)(?:\s*\([^)]*\))?\s*(?:de\s*)?:?\s*([\d.,]+\s*m(?:²|2))",
]
_BED_RES = [r"(?:dormit[óo]rios?|quartos?)\s*:\s*(\d+)",
            r"(\d+)\s*(?:dormit[óo]rios?|dorms?\.?|quartos?)\b"]
_PARK_RES = [r"(\d+)\s*vagas?\b", r"\b(uma|duas|tr[êe]s)\s*vagas?\b", r"vagas?(?: de garagem)?\s*:\s*(\d+)"]
_WORDNUM = {"uma": 1, "duas": 2, "tres": 3}
_APPR_RE = r"(?:valor (?:de )?avalia(?:[çc][ãa]o|do)|avaliado em|avalia[çc][ãa]o)[^R\d]{0,40}(R\$\s*[\d.,]+)"


def _detail(s, url: str) -> dict:
    r = get(s, url)
    soup = BeautifulSoup(r.text, "lxml")
    d: dict = {}
    h4 = soup.select_one("h4.mt-4")
    d["auction"] = _txt(h4) or None
    head = soup.find("i", class_="fa-thumbtack")
    head_txt = _txt(head.parent) if head else ""
    if "|" in head_txt:
        d["type"], d["city"] = [x.strip() for x in head_txt.split("|", 1)]
    else:
        d["type"], d["city"] = None, head_txt or None
    addr = desc = None
    for lab in soup.select("div.fw-bold"):
        t = _txt(lab)
        if t.startswith("Endereço") and not addr:
            nxt = lab.find_next_sibling("div")
            addr = _txt(nxt) or None
        elif t.startswith("Descrição completa") and not desc:
            nxt = lab.find_next_sibling("div")
            body = nxt.find("div") if nxt else None
            desc = _txt(body or nxt) or None
    d["address"], d["description"] = addr, desc
    for th in soup.select("table th"):
        if _txt(th).startswith("Modalidade"):
            d["sale_mode"] = _txt(th.find_next_sibling("td")) or None
    m = re.search(r"lat:\s*parseFloat\('(-?[\d.]+)'\)[^\n]*\n\s*lng:\s*parseFloat\('(-?[\d.]+)'\)", r.text)
    d["lat"] = d["lon"] = None
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        # ignore the page's Brazil-wide fallback / empty coords; keep anything near Curitiba
        if -26.2 < lat < -25.1 and -49.7 < lon < -48.9:
            d["lat"], d["lon"] = lat, lon
    text = desc or ""
    d["area_m2"] = d["bedrooms"] = d["parking"] = None
    for rx in _AREA_RES:
        mm = re.search(rx, text, re.I)
        if mm and parse_area(mm.group(1)):
            d["area_m2"] = parse_area(mm.group(1))
            break
    for rx in _BED_RES:
        mm = re.search(rx, text, re.I)
        if mm:
            d["bedrooms"] = int(mm.group(1))
            break
    for rx in _PARK_RES:
        mm = re.search(rx, text, re.I)
        if mm:
            g = norm(mm.group(1))
            d["parking"] = int(g) if g.isdigit() else _WORDNUM.get(g)
            break
    mm = re.search(_APPR_RE, text, re.I)
    d["appraisal"] = parse_brl(mm.group(1)) if mm else None
    return d


def _is_apt(*texts: str | None) -> bool:
    # base.is_apartment misses 'Ap. 304' (its pattern needs a word char right after "ap.")
    return is_apartment(*texts) or any(
        re.search(r"\bap(?:to|t)?\.?\s*(?:n[º°o.]*\s*)?\d", norm(t)) for t in texts if t)


def _neighborhood(addr: str | None, desc: str | None) -> str | None:
    # address: 'Rua X, 1166. Ed. Y. Ap. 304, Bairro - Cidade/UF'
    if addr:
        m = re.search(r",\s*([^,]+?)\s*-\s*[^-,]+/[A-Z]{2}\s*$", addr)
        if m and not re.match(r"^\d", m.group(1)):
            return re.sub(r"^bairro\s+", "", m.group(1).strip(), flags=re.I)
    # description: 'Curitiba-PR. Bairro Água Verde. Rua ...'
    if desc:
        m = re.match(r"\s*[^.]+?-\s*PR\.\s*(?:Bairro\s+)?([^.]+)\.", desc)
        if m:
            return m.group(1).strip()
    return None


def _modality(*texts: str | None) -> str | None:
    t = norm(" ".join(x for x in texts if x))
    if "venda direta" in t:
        return "Venda Direta"
    if re.search(r"\(af\)|alienacao fiduciaria|extrajudicial|lei 9\.?514", t):
        return "Extrajudicial"
    if re.search(r"judicial|vara |processo|tribunal|tjsp|tjpr|trt", t):
        return "Judicial"
    if "banco" in t:
        return "Extrajudicial"
    return None


def fetch() -> list[dict]:
    s = session()
    cidades = _curitiba_city_values(s)  # raises SourceError if the site is down
    cards, seen = [], set()
    for cidade in cidades:
        for c in _search(s, cidade):
            key = (c["leilao"], c["lote"])
            if key not in seen:
                seen.add(key)
                cards.append(c)

    out = []
    for c in cards:
        try:
            d = _detail(s, c["url"])
        except Exception:
            d = {}
        type_txt = d.get("type") or ""
        if not _is_apt(type_txt, c["desc"], d.get("description")):
            continue
        # site type wins when it says something else (e.g. 'Casas' whose text mentions 'apto')
        if type_txt and not is_apartment(type_txt) and re.search(
                r"\b(casa|terreno|galp|loja|sala|predio|rural|lote)\b", norm(type_txt)):
            continue
        # descriptions read 'Cidade-UF. Bairro X. Rua Y, N. Casa. ...' and sometimes contradict
        # the lot type (house filed under Apartamentos), so trust an explicit non-apt description
        desc_n = norm(d.get("description"))
        if desc_n and not _is_apt(d.get("description")) and re.search(
                r"\b(casa|sobrado|terreno|galpao|predio|sala comercial|loja)\b", desc_n):
            continue
        if not is_curitiba(d.get("city"), c.get("city")):
            continue
        addr = d.get("address") or c["desc"]
        if addr and not is_curitiba(addr):
            addr = f"{addr}, Curitiba - PR"
        title = f"{type_txt or 'Apartamento'} - {d.get('address') or c['desc']}"
        out.append(make_listing(
            source=SOURCE, url=c["url"], id=f"freitas-{c['leilao']}-{c['lote']}", title=title,
            address=addr, neighborhood=_neighborhood(d.get("address"), d.get("description")),
            area_m2=d.get("area_m2"), bedrooms=d.get("bedrooms"), parking=d.get("parking"),
            appraisal=d.get("appraisal"),
            price=c.get("price"),
            first_date=c.get("first_date") or c.get("date"),
            first_price=c.get("first_price") if c.get("first_date") else c.get("price"),
            second_date=c.get("second_date"), second_price=c.get("second_price"),
            modality=_modality(d.get("description"), d.get("auction")),
            status=(c.get("status") or "").title() or None,
            image=c.get("image"), lat=d.get("lat"), lon=d.get("lon"),
            extra={k: v for k, v in {
                "auction": d.get("auction"), "price_label": c.get("price_label"),
                "sale_mode": d.get("sale_mode"), "description": d.get("description"),
            }.items() if v},
        ))
    return out
