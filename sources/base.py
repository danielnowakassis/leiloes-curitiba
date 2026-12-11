"""Shared contract for every source scraper.

Each module in sources/ exposes:

    SOURCE = "Nome do Site"
    def fetch() -> list[dict]

and every dict is built with make_listing(...) so all sources share the same keys.
fetch() must return ONLY apartments in Curitiba-PR (filter as early as the site allows,
then double-check with is_curitiba / is_apartment). It must never raise for a single bad
card: skip it. If the whole site is unreachable, raise SourceError with a short reason.
"""
from __future__ import annotations

import re
import time
import unicodedata

import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


class SourceError(Exception):
    pass


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    })
    return s


def get(s: requests.Session, url: str, *, retries: int = 2, pause: float = 1.0, **kw):
    """GET with small retry + polite pause. Raises SourceError on final failure."""
    kw.setdefault("timeout", 30)
    last = None
    for i in range(retries + 1):
        try:
            r = s.get(url, **kw)
            if r.status_code == 200:
                time.sleep(pause)
                return r
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:  # network error
            last = str(e)
        time.sleep(2 * (i + 1))
    raise SourceError(f"{url}: {last}")


def norm(text: str | None) -> str:
    """lowercase, no accents, collapsed spaces."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().lower()


def is_curitiba(*texts: str | None) -> bool:
    return any(re.search(r"\bcuritiba\b", norm(t)) for t in texts if t)


def is_apartment(*texts: str | None) -> bool:
    t = " ".join(norm(x) for x in texts if x)
    return bool(re.search(r"\b(apartamentos?|aptos?|flats?|coberturas?|kitnets?|kitinetes?|studios?|estudios?|duplex)\b"
                          r"|\bap(?:to|t)?\.?\s*(?:n[o.]?\s*)?\d", t))


def parse_brl(text) -> float | None:
    """'R$ 186.538,56' -> 186538.56 ; numbers pass through."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = re.search(r"(\d{1,3}(?:\.\d{3})+|\d+)(,\d{1,2})?", str(text))
    if not m:
        return None
    whole = m.group(1).replace(".", "")
    cents = (m.group(2) or ",0")[1:]
    try:
        return float(f"{whole}.{cents}")
    except ValueError:
        return None


def parse_area(text) -> float | None:
    """'42 m²' / '42,5m2' / '170.38 m²' / '1.234,5 m²' -> float"""
    if not text:
        return None
    m = re.search(r"(\d[\d.,]*)\s*m(?:²|2)", str(text), re.I)
    if not m:
        return None
    n = m.group(1).rstrip(".,")
    if "," in n:                       # Brazilian: 1.234,56
        n = n.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", n):  # 1.234 -> thousands
        n = n.replace(".", "")
    try:
        return float(n)
    except ValueError:
        return None


def make_listing(*, source: str, url: str, title: str, id: str | None = None,
                 address: str | None = None, neighborhood: str | None = None,
                 city: str = "Curitiba", state: str = "PR",
                 property_type: str = "Apartamento", area_m2: float | None = None,
                 bedrooms: int | None = None, parking: int | None = None,
                 appraisal: float | None = None, price: float | None = None,
                 first_date: str | None = None, first_price: float | None = None,
                 second_date: str | None = None, second_price: float | None = None,
                 modality: str | None = None, status: str | None = None,
                 image: str | None = None, lat: float | None = None,
                 lon: float | None = None, extra: dict | None = None) -> dict:
    """
    price        = current minimum bid / sale price (the number to show on the map)
    appraisal    = valor de avaliação, if known
    first_*/second_* = 1ª / 2ª praça (dates as ISO 'YYYY-MM-DD' or 'YYYY-MM-DDTHH:MM')
    modality     = 'Judicial' | 'Extrajudicial' | 'Venda Direta' | 'Licitação' | ...
    """
    if price is None:
        # price of the next praça still to come; otherwise the lowest known
        today = __import__("datetime").date.today().isoformat()
        upcoming = [(d, p) for d, p in ((first_date, first_price), (second_date, second_price))
                    if p and d and d[:10] >= today]
        price = upcoming[0][1] if upcoming else (second_price or first_price)
    discount = None
    if appraisal and price and appraisal > 0:
        discount = round(100 * (1 - price / appraisal), 1)
    return {
        "source": source, "id": id or url, "url": url, "title": title.strip() if title else "",
        "property_type": property_type, "address": address, "neighborhood": neighborhood,
        "city": city, "state": state, "area_m2": area_m2, "bedrooms": bedrooms,
        "parking": parking, "appraisal": appraisal, "price": price, "discount_pct": discount,
        "first_date": first_date, "first_price": first_price,
        "second_date": second_date, "second_price": second_price,
        "modality": modality, "status": status, "image": image,
        "lat": lat, "lon": lon, "extra": extra or {},
    }


def br_date_to_iso(text: str | None) -> str | None:
    """'22/02/2027 às 11:30' -> '2027-02-22T11:30' ; '22/02/2027' -> '2027-02-22'"""
    if not text:
        return None
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})(?:\D+(\d{1,2})[:h](\d{2}))?", text)
    if not m:
        return None
    d, mo, y, h, mi = m.groups()
    iso = f"{y}-{mo}-{d}"
    return f"{iso}T{int(h):02d}:{mi}" if h else iso
