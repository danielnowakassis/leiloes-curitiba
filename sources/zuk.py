"""Portal Zuk (https://www.portalzuk.com.br).

The site is server-rendered (Laravel). The city listing lives at
    /leilao-de-imoveis/c/todos-imoveis/pr/regiao/curitiba
(30 cards per page; further pages come from POST /leilao-de-imoveis/mais with the
CSRF token). Each listing page also embeds `var properties = [...]` with every lot
of the site and its coordinates (la/lo), keyed by lot id (ilo) -> used for lat/lon.
Detail pages carry the full address (with unit complement), areas, vagas and a
dataLayer with the property type.
"""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from . import base


_PLURAL = re.compile(r"\b(apartamento|cobertura|kitnet|kitinete|studio|estudio|flat|duplex)(?:s|es)\b", re.I)


def _is_apt(*texts) -> bool:
    """base.is_apartment, also accepting plurals ('Apartamentos', 'Coberturas')."""
    return base.is_apartment(*[_PLURAL.sub(r"\1", t or "") for t in texts])

SOURCE = "Portal Zuk"
BASE = "https://www.portalzuk.com.br"
LIST_URL = BASE + "/leilao-de-imoveis/c/todos-imoveis/pr/regiao/curitiba"
MORE_URL = BASE + "/leilao-de-imoveis/mais"


def _clean(t: str | None) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def _properties(html: str) -> dict[int, dict]:
    m = re.search(r"var properties\s*=\s*(\[.*?\]);", html, re.S)
    if not m:
        return {}
    try:
        return {int(p["ilo"]): p for p in json.loads(m.group(1)) if p.get("ilo")}
    except (ValueError, KeyError, TypeError):
        return {}


def _parse_cards(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for card in soup.select("div.card_lotes_div"):
        try:
            a = card.select_one(".card-property-image-wrapper a[href]") or card.select_one("a[href*='/imovel/']")
            if not a:
                continue
            url = a["href"]
            m = re.search(r"/(\d+)-(\d+)/?$", url)
            ilo = int(m.group(2)) if m else None
            tipo = _clean(card.select_one(".card-property-price-lote").get_text()) if card.select_one(".card-property-price-lote") else ""
            addr_spans = card.select(".card-property-address span")
            cityline = _clean(addr_spans[0].get_text(" ")) if addr_spans else ""
            street = _clean(addr_spans[1].get_text(" ")) if len(addr_spans) > 1 else ""
            street = re.sub(r"\s+,", ",", street)
            neigh = cityline.split(" - ", 1)[1].strip() if " - " in cityline else None
            infos = {}
            for li in card.select(".card-property-infos .card-property-info"):
                use = li.select_one("use")
                icon = (use.get("xlink:href") or use.get("href") or "") if use else ""
                infos[icon.lstrip("#")] = _clean(li.get_text(" "))
            pracas = []
            for li in card.select("li.card-property-price"):
                val = li.select_one(".card-property-price-value")
                if not val:
                    continue
                lab = li.select_one(".card-property-price-label")
                dt = li.select_one(".card-property-price-data")
                pracas.append({
                    "label": _clean(lab.get_text()) if lab else "",
                    "price": base.parse_brl(val.get_text(" ")),
                    "date": base.br_date_to_iso(dt.get_text(" ")) if dt else None,
                })
            img = a.select_one("img")
            news = card.select_one(".card-property-news")
            out.append({
                "url": url, "ilo": ilo, "tipo": tipo, "cityline": cityline, "street": street,
                "neighborhood": neigh, "infos": infos, "pracas": pracas,
                "image": img.get("src") if img else None,
                "title_attr": _clean(a.get("title")),
                "news": _clean(news.get_text()) if news else None,
            })
        except Exception:  # broken card: skip
            continue
    return out


def _detail(s, url: str) -> dict:
    """Full address line, areas, vagas, dormitórios, dataLayer fields."""
    d: dict = {}
    try:
        html = base.get(s, url).text
    except base.SourceError:
        return d
    for k in ("tipoImovel", "cidade", "bairro", "comitente", "codZ", "leilaoId"):
        m = re.search(rf"'{k}'\s*:\s*'([^']*)'", html)
        if m:
            d[k] = m.group(1).strip()
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "svg", "noscript"]):
        t.decompose()
    lines = [_clean(x) for x in soup.get_text("\n").split("\n")]
    lines = [x for x in lines if x]
    for i, ln in enumerate(lines):
        if ln.endswith("à venda em leilão") and i + 1 < len(lines):
            # following lines: street / "- complement" / "- bairro - Cidade /" / "UF"
            parts = []
            for nxt in lines[i + 1:i + 6]:
                if nxt.startswith("Entre em nosso canal"):
                    break
                parts.append(nxt)
            d["full_address"] = _clean(" ".join(parts)).replace(" /", "/").replace("/ ", "/")
            break
    text = "\n".join(lines)
    for key, pat in (("area_priv", r"Metragem\s+privativa\s+([\d.,]+)\s*m"),
                     ("area_const", r"Metragem\s+constru[ií]da\s+([\d.,]+)\s*m"),
                     ("area_total", r"Metragem\s+total\s+([\d.,]+)\s*m"),
                     ("area_util", r"Metragem\s+[úu]til\s+([\d.,]+)\s*m"),
                     ("vagas", r"\nVagas?\n(\d+)"),
                     ("dorms", r"\nDormit[óo]rios?\n(\d+)"),
                     ("appraisal", r"[Vv]alor\s+de\s+avalia[çc][ãa]o[:\s]*R\$\s*([\d.,]+)")):
        m = re.search(pat, text)
        if m:
            d[key] = m.group(1)
    m = re.search(r"Descri[çc][ãa]o do im[óo]vel\n(.+)", text)
    if m:
        d["description"] = m.group(1)[:600]
        if "dorms" not in d:
            m2 = re.search(r"(\d+|um|uma|dois|duas|tr[eê]s|quatro)\s+(?:dormit[óo]rios|quartos)", m.group(1), re.I)
            if m2:
                words = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3, "quatro": 4}
                v = m2.group(1).lower()
                d["dorms"] = v if v.isdigit() else words.get(v)
    return d


def _num(x) -> float | None:
    if x in (None, ""):
        return None
    try:
        return float(str(x).replace(".", "").replace(",", ".")) if isinstance(x, str) else float(x)
    except ValueError:
        return None


def fetch() -> list[dict]:
    s = base.session()
    r = base.get(s, LIST_URL)
    html = r.text
    props = _properties(html)
    tok = re.search(r'name="_token"\s+value="([^"]+)"', html) or re.search(r'_token:\s*"([^"]+)"', html)
    m = re.search(r'list-header-opportunities"><strong>(\d+)', html)
    total = int(m.group(1)) if m else None
    cards = _parse_cards(html)
    page_html_count = html.count('data-parceiro="0"')
    # pagination: "Carregar mais" -> POST /leilao-de-imoveis/mais
    guard = 0
    while tok and total and len(cards) < total and guard < 50:
        guard += 1
        try:
            p = s.post(MORE_URL, data={
                "limit": len(cards), "count_imovel_zuk": page_html_count, "path": LIST_URL,
                "bounds": "", "order": "data_leilao", "div_parceiro_count": 0,
                "_token": tok.group(1)},
                headers={"X-Requested-With": "XMLHttpRequest", "Referer": LIST_URL}, timeout=30)
        except Exception:
            break
        if p.status_code != 200:
            break
        more = _parse_cards(p.text)
        if not more:
            break
        known = {c["url"] for c in cards}
        new = [c for c in more if c["url"] not in known]
        if not new:
            break
        cards += new
        page_html_count += p.text.count('data-parceiro="0"')
        base.time.sleep(1)

    results = []
    for c in cards:
        try:
            city_txt = c["cityline"].split(" - ", 1)[0]
            m = re.search(r"/imovel/[a-z]{2}/([^/]+)/", c["url"])
            if not (base.is_curitiba(city_txt) or (m and m.group(1) == "curitiba")):
                continue
            if not _is_apt(c["tipo"]):
                continue
            det = _detail(s, c["url"])
            tipo = det.get("tipoImovel") or c["tipo"]
            if not _is_apt(tipo, c["tipo"]):
                continue
            if det.get("cidade") and not base.is_curitiba(det["cidade"]):
                continue
            prop = props.get(c["ilo"] or -1, {})
            neigh = det.get("bairro") or c["neighborhood"]
            address = det.get("full_address") or ", ".join(x for x in (c["street"], neigh, "Curitiba - PR") if x)

            pr = c["pracas"]
            first_price = first_date = second_price = second_date = None
            if pr:
                first_price, first_date = pr[0]["price"], pr[0]["date"]
            if len(pr) > 1:
                second_price, second_date = pr[1]["price"], pr[1]["date"]
            price = second_price or first_price

            # area
            area = None
            for k in ("area_priv", "area_util", "area_const", "area_total"):
                area = _num(det.get(k))
                if area:
                    break
            if not area:
                area = base.parse_area(c["infos"].get("icon-area"))
            if not area and prop:
                area = next((float(prop[k]) for k in ("a_pri", "a_uti", "a_con", "a_tot") if float(prop.get(k) or 0) > 0), None)

            beds = det.get("dorms") or c["infos"].get("icon-bed")
            try:
                beds = int(re.search(r"\d+", str(beds)).group()) if beds else None
            except AttributeError:
                beds = None
            if beds is None and prop and int(prop.get("if_dorm", -1)) > 0:
                beds = int(prop["if_dorm"])
            parking = det.get("vagas") or c["infos"].get("icon-car")
            try:
                parking = int(re.search(r"\d+", str(parking)).group()) if parking else None
            except AttributeError:
                parking = None

            # appraisal: explicit on detail (judicial lots) or derived from Zuk's
            # "% abaixo" (i_abaixo) relative to the current minimum bid
            appraisal = base.parse_brl(det.get("appraisal")) if det.get("appraisal") else None
            derived = False
            if not appraisal and prop and price:
                try:
                    pct = float(prop.get("i_abaixo") or 0)
                    if 0 < pct < 95:
                        appraisal = round(price / (1 - pct / 100), 2)
                        derived = True
                except (TypeError, ValueError):
                    pass

            if prop.get("c_jud"):
                modality = "Judicial"
            elif prop.get("i_prop") or (pr and pr[0]["label"].lower().startswith("valor")):
                modality = "Venda Direta"
            else:
                modality = "Extrajudicial"
            status = "Recebendo propostas" if modality == "Venda Direta" else "Aberto"

            lat = lon = None
            try:
                if prop.get("la") and prop.get("lo"):
                    lat, lon = float(prop["la"]), float(prop["lo"])
            except (TypeError, ValueError):
                pass

            title = f"{tipo} - {c['street']} - {neigh or ''}".strip(" -")
            results.append(base.make_listing(
                source=SOURCE, url=c["url"], title=title,
                id=f"zuk-{c['ilo']}" if c["ilo"] else None,
                address=address, neighborhood=neigh, property_type=tipo or "Apartamento",
                area_m2=area, bedrooms=beds, parking=parking, appraisal=appraisal,
                price=price, first_date=first_date, first_price=first_price,
                second_date=second_date, second_price=second_price,
                modality=modality, status=status, image=c["image"], lat=lat, lon=lon,
                extra={
                    "comitente": det.get("comitente"),
                    "codigo": det.get("codZ"),
                    "ocupacao": c["news"] or ("Ocupado" if prop.get("i_ocu") == 1 else None),
                    "geo_precision": prop.get("tl"),
                    "appraisal_derived": derived,
                    "description": det.get("description"),
                },
            ))
        except Exception:
            continue
    return results
