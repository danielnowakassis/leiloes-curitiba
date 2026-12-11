"""Sold Leilões (https://www.sold.com.br) — a Superbid Exchange storefront.

The site is a React app; listings come from Superbid's public JSON API
(offer-query.superbid.net), restricted to Sold's stores (ids from
https://siteconfig.superbid.net/www.sold.com.br/style.config.json).
We query real estate (productType "imoveis") in the state of Paraná, page through it,
then keep only Curitiba apartments. Everything (address, praças, areas, coordinates)
is in the JSON, so no detail pages are fetched.
"""
from __future__ import annotations

import html as htmllib
import re
import unicodedata

from . import base


_PLURAL = re.compile(r"\b(apartamento|cobertura|kitnet|kitinete|studio|estudio|flat|duplex)(?:s|es)\b", re.I)


def _is_apt(*texts) -> bool:
    """base.is_apartment, also accepting plurals ('Apartamentos', 'Coberturas')."""
    return base.is_apartment(*[_PLURAL.sub(r"\1", t or "") for t in texts])

SOURCE = "Sold Leilões"
SITE = "https://www.sold.com.br"
CONFIG_URL = "https://siteconfig.superbid.net/www.sold.com.br/style.config.json"
API = "https://offer-query.superbid.net/offers/"
DEFAULT_STORES = [1161, 1741]
DEFAULT_PORTALS = [2, 15]
PAGE_SIZE = 100
HEADERS = {"Origin": SITE, "Referer": SITE + "/", "Accept": "application/json"}

NOT_APT_SUBCATS = {"casas", "sobrados", "terrenos", "terrenos urbanos", "terrenos rurais", "salas",
                   "galpoes", "predios", "fazendas", "sitios", "glebas", "negocios", "lojas",
                   "agencias bancarias", "depositos & armazens", "hotel & pousada", "instalacoes"}


def _ids(v, default):
    if isinstance(v, list) and v:
        return "[" + ",".join(str(int(x)) for x in v) + "]"
    if isinstance(v, (int, str)) and str(v).isdigit():
        return f"[{v}]"
    return "[" + ",".join(map(str, default)) + "]"


def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def _dt(s: str | None) -> str | None:
    if not s:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})", s)
    return f"{m.group(1)}T{m.group(2)}" if m else s[:10]


def _strip_html(s: str | None) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return htmllib.unescape(s)


def _template(product: dict) -> dict:
    out = {}
    for g in (product.get("template") or {}).get("groups") or []:
        for p in g.get("properties") or []:
            v = p.get("value")
            if p.get("id") and v not in (None, ""):
                out[p["id"]] = str(v).strip()
    return out


def _area_value(v: str | None) -> float | None:
    """Template areas come as '170.38', '65,69', '1.234,56' or '65,69 m²'."""
    if not v:
        return None
    m = re.search(r"\d[\d.,]*", v)
    if not m:
        return None
    n = m.group().rstrip(".,")
    if "," in n:
        n = n.replace(".", "").replace(",", ".")
    elif n.count(".") == 1 and len(n.split(".")[1]) != 3:
        pass  # '170.38' -> decimal point
    else:
        n = n.replace(".", "")
    try:
        a = float(n)
    except ValueError:
        return None
    return a if 5 <= a <= 100000 else None


def _int(pat: str, *texts) -> int | None:
    for t in texts:
        m = re.search(pat, t or "", re.I)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                pass
    return None


def _offer_to_listing(o: dict) -> dict | None:
    p = o.get("product") or {}
    loc = p.get("location") or {}
    city = loc.get("city") or ""
    if not base.is_curitiba(city.split(" - ")[0]):
        return None
    subcat = ((p.get("subCategory") or {}).get("description") or "")
    short = p.get("shortDesc") or ""
    if _is_apt(subcat):
        ok = True
    elif base.norm(subcat) in NOT_APT_SUBCATS:
        ok = False
    else:
        ok = _is_apt(short)
    if not ok:
        return None

    tpl = _template(p)
    desc = _strip_html(p.get("detailedDescription") or (o.get("offerDescription") or {}).get("offerDescription"))
    oid = o.get("id")
    url = f"{SITE}/oferta/{_slug(short)[:150]}-{oid}"

    neigh = loc.get("neighborhood")
    address = tpl.get("endereco")
    if not address:
        street = loc.get("street")
        address = ", ".join(x for x in (street, neigh, "Curitiba - PR") if x) if street else None
    elif not base.is_curitiba(address):
        address = f"{address}, Curitiba - PR"

    area = None
    for k in ("areaprivativa", "areautil", "areaconstruida", "areatotal"):
        area = _area_value(tpl.get(k))
        if area:
            break
    if not area:
        area = base.parse_area(short) or base.parse_area(desc)

    beds = _int(r"(\d+)", tpl.get("quartos")) or _int(r"(\d+)\s*(?:quartos?|dormit[óo]rios?|dorms?\.?)\b", short, desc)
    parking = _int(r"(\d+)", tpl.get("quantidadedevagas")) or _int(r"(\d+)\s*vagas?\b", short, desc)

    stages = ((o.get("eventPipeline") or (o.get("auction") or {}).get("eventPipeline") or {}).get("stages") or [])
    stages = [s for s in stages if not s.get("isAfterMarket")]
    first_price = first_date = second_price = second_date = None
    if stages:
        first_price, first_date = stages[0].get("initialBidValue"), _dt(stages[0].get("endDate"))
    if len(stages) > 1:
        second_price, second_date = stages[1].get("initialBidValue"), _dt(stages[1].get("endDate"))
    det = o.get("offerDetail") or {}
    current_min = det.get("currentMinBid") or o.get("price")
    # price: same convention as base.make_listing (lowest scheduled praça);
    # the bid currently accepted by the site goes to extra["current_min_bid"]
    price = second_price or first_price or current_min
    if not stages:
        first_price, first_date = det.get("initialBidValue") or o.get("price"), _dt(o.get("endDate"))

    appraisal = None
    m = re.search(r"avalia[çc][ãa]o[^R\n]{0,40}R\$\s*([\d.,]+)", desc, re.I)
    if m:
        appraisal = base.parse_brl(m.group(1))

    auction = o.get("auction") or {}
    subm = " ".join((x.get("subMarketplaceDesc") or "") for x in auction.get("subMarketplaces") or [])
    tipo_venda = base.norm(tpl.get("tipodevenda"))
    if p.get("judicial") or "judicial" in base.norm(subm) or "judicial" in tipo_venda:
        modality = "Judicial"
    elif base.norm(auction.get("modalityDesc")) in ("tomada de preco", "venda direta", "shopping") or o.get("isShopping"):
        modality = "Venda Direta"
    else:
        modality = "Extrajudicial"

    st = o.get("offerStatus") or {}
    if st.get("sold"):
        status = "Vendido"
    elif st.get("closed") or st.get("closedToBids"):
        status = "Encerrado"
    elif st.get("makeYourProposal"):
        status = "Recebendo propostas"
    else:
        status = "Aberto"

    lat = lon = None
    geo = loc.get("locationGeo") or {}
    if loc.get("displayOnMap") and geo.get("lat") and geo.get("lon"):
        lat, lon = float(geo["lat"]), float(geo["lon"])

    img = p.get("thumbnailUrl")
    if not img:
        gal = p.get("galleryJson") or []
        img = gal[0].get("link") if gal else None

    return base.make_listing(
        source=SOURCE, url=url, title=short or f"{subcat} em Curitiba", id=f"sold-{oid}",
        address=address, neighborhood=neigh, property_type=subcat.rstrip("s") or "Apartamento",
        area_m2=area, bedrooms=beds, parking=parking, appraisal=appraisal, price=price,
        first_date=first_date, first_price=first_price, second_date=second_date,
        second_price=second_price, modality=modality, status=status, image=img,
        lat=lat, lon=lon,
        extra={
            "auction": auction.get("desc"),
            "modality_raw": auction.get("modalityDesc"),
            "praca": auction.get("judicialPracaDescription"),
            "ocupacao": tpl.get("situacao"),
            "matricula": tpl.get("matricula"),
            "seller": (o.get("seller") or {}).get("name"),
            "approx_geo": None if lat else ({"lat": geo.get("lat"), "lon": geo.get("lon")} if geo else None),
            "total_bids": o.get("totalBids"),
            "current_min_bid": current_min,
        },
    )


def fetch() -> list[dict]:
    s = base.session()
    stores, portals = DEFAULT_STORES, DEFAULT_PORTALS
    try:
        cfg = base.get(s, CONFIG_URL, headers=HEADERS, pause=0.3).json()
        stores = cfg.get("storeId") or stores
        portals = cfg.get("portalId") or portals
    except Exception:
        pass
    store_f, portal_f = _ids(stores, DEFAULT_STORES), _ids(portals, DEFAULT_PORTALS)
    filt = f"product.productType.description:imoveis;stores.id:{store_f};product.location.state:Paraná"

    offers, seen = [], set()
    page, total = 1, None
    while page <= 100:
        url = (f"{API}?portalId={portal_f}&requestOrigin=store&locale=pt_BR"
               f"&timeZoneId=America%2FSao_Paulo&searchType=opened&filter={filt}"
               f"&pageNumber={page}&pageSize={PAGE_SIZE}&orderBy=endDate:asc")
        data = base.get(s, url, headers=HEADERS).json()  # raises SourceError if API is down
        total = data.get("total") or 0
        batch = data.get("offers") or []
        for o in batch:
            if o.get("id") not in seen:
                seen.add(o.get("id"))
                offers.append(o)
        if not batch or len(offers) >= total:
            break
        page += 1

    results = []
    for o in offers:
        try:
            item = _offer_to_listing(o)
            if item:
                results.append(item)
        except Exception:
            continue
    return results
