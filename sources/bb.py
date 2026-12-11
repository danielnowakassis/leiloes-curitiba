"""Seu Imóvel BB (seuimovelbb.com.br) - Banco do Brasil's own property showcase.

Server-rendered PHP + jQuery. The catalogue is loaded by
  POST /catalogo  {pagina, categorias, tipoVenda, tipoPagamento, evolua,
                   localidade='UF|Cidade|Bairro', minimo, maximo, texto, ordem, contento, cppnp}
which returns JSON {sucesso, imoveis (count), lista (cards HTML), paginacao (HTML)}.
'cppnp' is a per-session token printed in every page (<div id="_cppnp">).
Detail pages /imovel/id/<n> carry the legal description, the partner auctioneer link
("Saiba mais" -> _redirecionar('<url>')) and Mapbox coordinates [lon, lat].
Sales are run by partner auctioneers (Escritório de Leilões, Lance no Leilão, ...).
"""
from __future__ import annotations

import datetime as dt
import html
import re

from bs4 import BeautifulSoup

from .base import (SourceError, get, is_apartment, is_curitiba, make_listing,
                   norm, parse_area, parse_brl, session)

SOURCE = "Seu Imóvel BB"
BASE = "https://seuimovelbb.com.br"
LOCALIDADE = "PR|Curitiba|"  # UF|Cidade|Bairro, as the site filter sends it
# rough Curitiba bbox, used to sanity-check site coordinates (some are clearly wrong)
LAT_RANGE = (-25.66, -25.33)
LON_RANGE = (-49.40, -49.18)


def _token(s) -> str:
    r = get(s, f"{BASE}/catalogo")
    m = re.search(r'id="_cppnp"[^>]*>\s*([0-9a-f]+)\s*<', r.text)
    if not m:
        raise SourceError("bb: session token (_cppnp) not found")
    return m.group(1)


def _list_page(s, tok: str, page: int, categorias: str) -> dict:
    data = dict(pagina=page, categorias=categorias, tipoVenda="", tipoPagamento="", evolua="",
                localidade=LOCALIDADE, minimo="0", maximo="9999999999", texto="",
                ordem=0, contento=0, cppnp=tok)
    try:
        r = s.post(f"{BASE}/catalogo", data=data, timeout=30,
                   headers={"X-Requested-With": "XMLHttpRequest", "Referer": f"{BASE}/catalogo"})
        js = r.json()
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"bb: catalogue request failed: {e}")
    if js.get("erro"):
        raise SourceError(f"bb: {js['erro']}")
    return js


def _visible(el) -> bool:
    return el is not None and "d-none" not in (el.get("class") or [])


def _card_date(text: str) -> str | None:
    """'Sexta, 18/12 às 11h' -> ISO, inferring the year."""
    m = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?:\D+(\d{1,2})h(\d{2})?)?", text or "")
    if not m:
        return None
    d, mo, y, h, mi = m.groups()
    today = dt.date.today()
    year = int(y) if y else today.year
    try:
        date = dt.date(year, int(mo), int(d))
        if not y and date < today - dt.timedelta(days=60):
            date = dt.date(year + 1, int(mo), int(d))
    except ValueError:
        return None
    iso = date.isoformat()
    return f"{iso}T{int(h):02d}:{mi or '00'}" if h else iso


def _parse_cards(lista_html: str) -> list[dict]:
    soup = BeautifulSoup(lista_html, "lxml")
    cards = []
    for card in soup.select("div.card.carta"):
        try:
            a = card.find("a", href=re.compile(r"/imovel/id/\d+"))
            pid = re.search(r"/imovel/id/(\d+)", a["href"]).group(1)
            img = card.select_one("img.foto")
            tipo = card.select_one(".tipo")
            share = card.select_one(".compartilhar")
            share_txt = ""
            if share and share.get("onclick"):
                m = re.search(r"_compartilhar\('(.*?)',\s*'", share["onclick"], re.S)
                share_txt = html.unescape(m.group(1)) if m else ""
            leiloes = card.select(".corpo-evento .leilao")
            modality, date, bb_id = None, None, None
            for el in leiloes:
                t = el.get_text(" ", strip=True)
                if not _visible(el) or not t:
                    continue
                if t.startswith("Leilão"):
                    modality = "Leilão"
                elif t.startswith("Venda direta"):
                    modality = "Venda Direta"
                elif re.search(r"\d{1,2}/\d{1,2}", t):
                    date = _card_date(t)
                m = re.search(r"ID\s*(\d+)", t)
                bb_id = bb_id or (m.group(1) if m else None)
            cards.append({
                "pid": pid,
                "image": (BASE + img["src"]) if img and img.get("src", "").startswith("/") else (img and img.get("src")),
                "tipo": tipo.get_text(" ", strip=True) if tipo else "",
                "price": parse_brl((card.select_one(".valor") or {}).get_text() if card.select_one(".valor") else None),
                "price_label": (card.select_one(".valor-rotulo").get_text(strip=True)
                                if card.select_one(".valor-rotulo") else None),
                "locacao": _visible(card.select_one(".venda-locacao")),
                "local": (card.select_one(".localidade").get_text(" ", strip=True)
                          if card.select_one(".localidade") else ""),
                "partner": (card.select_one(".parceiro").get_text(" ", strip=True).replace("Parceiro:", "").strip()
                            if card.select_one(".parceiro") else None),
                "share": share_txt,
                "modality": modality,
                "date": date,
                "bb_id": bb_id,
            })
        except Exception:  # noqa: BLE001 - skip broken card
            continue
    return cards


def _address(desc: str) -> str | None:
    t = re.sub(r"\s+", " ", desc)
    stop = r"(?=\.?\s*(?:Melhor|Matr[ií]cula|Inscri|Cadastr|a\)|O im[óo]vel|Obs)|\.\s*$|$)"
    pats = [
        r"Localiza[çc][ãa]o:\s*(.+?)" + stop,
        r"(?:situad|localizad)[oa]s?\s+(?:na|no|à|em)\s+(.+?)" + stop,
        r",\s+na\s+((?:Rua|R\.|Avenida|Av\.|Alameda|Al\.|Travessa|Rodovia|Praça|Estrada)\b.+?)" + stop,
        r"\b((?:Rua|Avenida|Av\.|Alameda|Travessa|Rodovia|Praça|Estrada)\s.+?)" + stop,
    ]
    for pat in pats:
        m = re.search(pat, t, re.I)
        if m and len(m.group(1)) > 5:
            return m.group(1).strip(" .,;")[:200]
    return None


def _detail(s, pid: str) -> dict:
    r = get(s, f"{BASE}/imovel/id/{pid}", pause=0.7)
    soup = BeautifulSoup(r.text, "lxml")
    out: dict = {}
    box = soup.select_one(".box-description .py-4")
    if box:
        out["description"] = re.sub(r"\s+", " ", box.get_text(" ", strip=True)).replace("\xa0", " ")
    num = soup.select_one(".valor .numero")
    if num:
        out["price"] = parse_brl(num.get_text())
    tit = soup.select_one(".valor .titulo")
    out["price_label"] = tit.get_text(strip=True) if tit else None
    aval = soup.select_one(".valor .avaliacao")
    if aval and parse_brl(aval.get_text()):
        out["appraisal"] = parse_brl(aval.get_text())
    m = re.search(r"_redirecionar\('([^']+)'\)", r.text)
    out["partner_url"] = m.group(1) if m else None
    m = re.search(r"coordenadas\s*=\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\]", r.text)
    if m:
        lon, lat = float(m.group(1)), float(m.group(2))
        if LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]:
            out["lat"], out["lon"] = lat, lon
    crumb = soup.select_one(".breadcrumb-item.active")
    out["city"] = crumb.get_text(strip=True) if crumb else None
    return out


def fetch() -> list[dict]:
    s = session()
    tok = _token(s)

    # All Curitiba property types (the city list is small), then filter apartments
    # ourselves: the card type + legal description catch mis-categorised items.
    cards: dict[str, dict] = {}
    page = 1
    while page <= 50:
        js = _list_page(s, tok, page, "")
        new = [c for c in _parse_cards(js.get("lista") or "") if c["pid"] not in cards]
        for c in new:
            cards[c["pid"]] = c
        pages = [int(x) for x in re.findall(r"_paginar\((\d+)\)", js.get("paginacao") or "")]
        if not new or not pages or max(pages) <= page:
            break
        page += 1

    out = []
    for c in cards.values():
        try:
            if c["tipo"] and norm(c["tipo"]) not in ("apartamento", "cobertura", "kitnet", "flat", "studio") \
                    and not is_apartment(c["share"]):
                continue
            d = _detail(s, c["pid"])
            desc = d.get("description") or c["share"]
            if not is_apartment(c["tipo"], desc):
                continue
            if not is_curitiba(d.get("city"), c["local"], desc):
                continue
            addr = _address(desc)
            m = re.search(r"([\d.,]+)\s*m[²2]\s*(?:de\s+)?[áa]rea\s+privativa", desc, re.I) \
                or re.search(r"[áa]rea\s+(?:privativa|[úu]til)[^\d]{0,25}([\d.,]+)\s*m", desc, re.I)
            area = parse_area(m.group(1) + "m2") if m else parse_area(desc)
            m = re.search(r"(\d+)\s*\(?\w*\)?\s*(?:dormit[óo]rios?|quartos?)", desc, re.I)
            beds = int(m.group(1)) if m else None
            m = re.search(r"(\d+)\s*\(?\w*\)?\s*vagas?", desc, re.I)
            parking = int(m.group(1)) if m else None
            price = d.get("price") or c["price"]
            is_leilao = c["modality"] == "Leilão"
            status = None
            if re.search(r"\bdesocupad", desc, re.I):
                status = "Desocupado"
            elif re.search(r"\bocupad", desc, re.I):
                status = "Ocupado"
            title = re.sub(r"^ID\s*\d+\s*", "", desc)[:140] or f"Apartamento {c['pid']}"
            out.append(make_listing(
                source=SOURCE,
                id=c["pid"],
                url=f"{BASE}/imovel/id/{c['pid']}",
                title=title,
                address=addr,
                area_m2=area,
                bedrooms=beds,
                parking=parking,
                appraisal=d.get("appraisal"),
                price=price,
                first_date=c["date"] if is_leilao else None,
                first_price=price if is_leilao else None,
                modality=("Extrajudicial" if is_leilao else "Venda Direta"),
                status=status,
                image=c["image"],
                lat=d.get("lat"),
                lon=d.get("lon"),
                extra={
                    "bb_id": c["bb_id"],
                    "price_label": d.get("price_label") or c["price_label"],
                    "partner": c["partner"],
                    "partner_url": d.get("partner_url"),
                    "venda_com_locacao": c["locacao"],
                    "description": desc,
                },
            ))
        except Exception:  # noqa: BLE001 - skip broken card
            continue
    return out
