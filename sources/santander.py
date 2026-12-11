"""Santander Imóveis (santanderimoveis.com.br) - Angular SPA.

The SPA calls (config found in /main-*.js):
  GET https://api.shi.santander.com.br/v1/real_estate_auctions/real_estate_properties
      ?_offset=<page-1>&_limit=<n>&city=Curitiba&state=PR&building_type_ids=1
      header x-api-key: <public key embedded in the bundle>
  -> {content:[...], pagination:{totalElements}}
Detail page in the SPA: https://www.santanderimoveis.com.br/details/<realEstatePropertyId>

STATUS: the API (and the site itself for headless Chrome) sits behind Akamai Bot Manager
and answers "Access Denied" (HTTP 403) to scripted clients, so fetch() raises SourceError.
listings_from_api(json) parses a response captured by a real browser (e.g. the JSON of the
real_estate_properties XHR saved by a browser agent), so that data can still be ingested.
"""
from __future__ import annotations

import os
import re

from .base import (SourceError, br_date_to_iso, is_apartment, is_curitiba, make_listing,
                   session)

SOURCE = "Santander Imóveis"
BROWSER_FILE = "leiloes-curitiba-santander.json"  # made by Claude in Chrome (BROWSER_PROMPTS.md)
SITE = "https://www.santanderimoveis.com.br"
API = "https://api.shi.santander.com.br/v1/real_estate_auctions/real_estate_properties"
API_KEY = os.environ.get("SANTANDER_API_KEY", "")  # public key from the site JS bundle (main*.js, "x-api-key")
APARTMENT_TYPE_ID = 1
PAGE_SIZE = 50


def _amount(x) -> float | None:
    if isinstance(x, dict):
        x = x.get("amount")
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def _iso(v) -> str | None:
    if not v:
        return None
    v = str(v)
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", v)
    if m:
        return f"{m.group(1)}T{m.group(2)}" if m.group(2) else m.group(1)
    return br_date_to_iso(v)


def _partner(sale: dict) -> tuple[str | None, str | None]:
    p = (sale or {}).get("salePartner") or {}
    name = p.get("salePartnerDescription")
    raw = p.get("salePartnerName") or ""
    url = raw.split("|", 1)[1].strip() if "|" in raw else None
    return name, url


def _one(e: dict) -> dict | None:
    addr = e.get("postalAddress") or {}
    city = (addr.get("city") or {}).get("cityName")
    uf = (addr.get("state") or {}).get("stateCode")
    btype = (e.get("buildingType") or {}).get("buildingTypeName") or ""
    desc = " ".join(filter(None, [e.get("description"), e.get("detailedDescription")]))
    if not is_curitiba(city) or (uf and uf != "PR"):
        return None
    if not (btype.lower().startswith("apartamento") or is_apartment(btype, desc)):
        return None
    fin = e.get("financialInformation") or {}
    sale = e.get("saleInformation") or {}
    phys = e.get("physicalCharacteristics") or {}
    areas = phys.get("areaCharacteristics") or {}
    qty = phys.get("quantityCharacteristics") or {}
    coords = e.get("coordinates") or {}
    pid = str(e.get("realEstatePropertyId"))

    street = addr.get("streetName")
    number = addr.get("streetBuildingIdentification")
    hood = addr.get("districtName")
    if street:
        full = ", ".join(filter(None, [street, number]))
        if hood:
            full += f" - {hood}"
    else:
        full = addr.get("fullAddress")

    imgs = sorted(e.get("images") or [], key=lambda i: (not i.get("isCoverImage"), i.get("displayOrder") or 0))
    partner_name, partner_url = _partner(sale)
    sale_type = ((sale.get("saleType") or {}).get("saleTypeName") or "")
    st = sale_type.lower()
    modality = ("Venda Direta" if "direta" in st or "venda online" in st
                else "Judicial" if "judicial" in st and "extra" not in st
                else "Extrajudicial" if "leil" in st else (sale_type or None))
    lat = coords.get("latitude")
    lon = coords.get("longitude")
    price = _amount(sale.get("initialSalePrice")) or _amount(sale.get("minimumSalePrice")) \
        or _amount(sale.get("salePrice"))
    return make_listing(
        source=SOURCE, id=pid, url=f"{SITE}/details/{pid}",
        title=f"{(btype or 'apartamento').replace('_', ' ').capitalize()} - {addr.get('fullAddress') or full or pid}",
        address=full, neighborhood=hood,
        area_m2=areas.get("privateArea") or areas.get("usableArea") or areas.get("builtArea") or areas.get("totalArea"),
        bedrooms=qty.get("bedroomCount"), parking=qty.get("parkingSpaceCount"),
        appraisal=_amount(fin.get("marketValue")),
        price=price,
        first_date=_iso(sale.get("auctionStartDate") or sale.get("eventDateTime")),
        second_date=_iso(sale.get("auctionEndDate")) if sale.get("auctionEndDate") != sale.get("auctionStartDate") else None,
        modality=modality,
        status=(e.get("occupationStatus") or {}).get("occupationStatusName"),
        image=(imgs[0].get("imageUrl") if imgs else None),
        lat=float(lat) if lat not in (None, "") else None,
        lon=float(lon) if lon not in (None, "") else None,
        extra={
            "dossier": e.get("dossierNumber"), "sale_type": sale_type,
            "partner": partner_name, "partner_url": partner_url,
            "minimum_sale_price": _amount(sale.get("minimumSalePrice")),
            "discount_rate": fin.get("discountRate"),
            "condo_fee": _amount(fin.get("condominiumFee")),
            "iptu": _amount(fin.get("annualPropertyTax")),
            "cep": addr.get("postCodeIdentification"),
            "description": desc or None,
        },
    )


def listings_from_api(js) -> list[dict]:
    """Parse a real_estate_properties response (dict with 'content', or a list of items)."""
    items = js.get("content", []) if isinstance(js, dict) else (js or [])
    out = []
    for e in items:
        try:
            item = _one(e)
            if item:
                out.append(item)
        except Exception:  # noqa: BLE001 - skip broken card
            continue
    return out


def fetch() -> list[dict]:
    s = session()
    s.headers.update({"x-api-key": API_KEY, "Origin": SITE, "Referer": SITE + "/",
                      "Accept": "application/json, text/plain, */*"})
    out, page, total = [], 0, None
    while page < 40:
        params = {"_offset": page, "_limit": PAGE_SIZE, "city": "Curitiba", "state": "PR",
                  "building_type_ids": APARTMENT_TYPE_ID}
        try:
            r = s.get(API, params=params, timeout=30)
        except Exception as e:  # noqa: BLE001
            raise SourceError(f"santander: {e}")
        if r.status_code == 403:
            raise SourceError("santander: Akamai 'Access Denied' (403) - needs real browser")
        if r.status_code != 200:
            raise SourceError(f"santander: HTTP {r.status_code}")
        try:
            js = r.json()
        except ValueError:
            raise SourceError("santander: non-JSON response (bot protection?) - needs real browser")
        out.extend(listings_from_api(js))
        if total is None:
            total = int(((js.get("pagination") or {}).get("totalElements")) or 0)
        page += 1
        if not js.get("content") or page * PAGE_SIZE >= total:
            break
    return out
