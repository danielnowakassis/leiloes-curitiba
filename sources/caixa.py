"""Imóveis da Caixa — official state CSV.

venda-imoveis.caixa.gov.br sits behind a bot-manager CAPTCHA, so this program does not
download it. Download it yourself (or ask Claude in Chrome, see BROWSER_PROMPTS.md):

    https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_PR.csv

and save it as  inbox/Lista_imoveis_PR.csv . This module parses whichever copy is there.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from pathlib import Path

from .base import SourceError, is_apartment, is_curitiba, make_listing, norm, parse_brl

SOURCE = "Caixa"
INBOX = Path(__file__).resolve().parent.parent / "inbox"
DETAIL = "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel={}"
PHOTO = "https://venda-imoveis.caixa.gov.br/fotos/F{}21.jpg"


def _find_csv() -> Path | None:
    files = sorted(INBOX.glob("*imoveis*PR*.csv"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def _read(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return list(csv.reader(io.StringIO(text), delimiter=";"))


def _col(header: list[str], *keys: str) -> int | None:
    h = [norm(x) for x in header]
    for k in keys:
        for i, x in enumerate(h):
            if k in x:
                return i
    return None


def _num(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text, re.I)
    return float(m.group(1).replace(",", ".")) if m else None


def fetch() -> list[dict]:
    path = _find_csv()
    if not path:
        raise SourceError("no inbox/Lista_imoveis_PR.csv yet (see BROWSER_PROMPTS.md)")
    rows = _read(path)
    hi = next((i for i, r in enumerate(rows)
               if any("uf" == norm(c) for c in r) and any("imovel" in norm(c) for c in r)), None)
    if hi is None:
        raise SourceError(f"{path.name}: header row not found")
    hdr = rows[hi]
    c_id = _col(hdr, "n do imovel", "numero do imovel", "imovel")
    c_city, c_nb = _col(hdr, "cidade"), _col(hdr, "bairro")
    c_addr, c_price = _col(hdr, "endereco"), _col(hdr, "preco")
    c_appr, c_desc = _col(hdr, "valor de avaliacao", "avaliacao"), _col(hdr, "descricao")
    c_mod, c_link = _col(hdr, "modalidade"), _col(hdr, "link")
    age = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")

    out = []
    for r in rows[hi + 1:]:
        if len(r) <= max(x for x in (c_id, c_city, c_addr) if x is not None):
            continue
        g = lambda i: r[i].strip() if i is not None and i < len(r) else ""
        city, desc = g(c_city), g(c_desc)
        if not is_curitiba(city) or not is_apartment(desc):
            continue
        num = re.sub(r"\D", "", g(c_id))
        nb = g(c_nb).title() or None
        street = g(c_addr)
        area = _num(r"([\d.,]+)\s*de [aá]rea privativa", desc) or _num(r"([\d.,]+)\s*de [aá]rea total", desc)
        out.append(make_listing(
            source=SOURCE, id=f"caixa-{num}", url=g(c_link) or DETAIL.format(num),
            title=f"{desc.split(',')[0].strip()} - {nb or ''} - Curitiba",
            address=f"{street}, {nb}, Curitiba, PR" if nb else f"{street}, Curitiba, PR",
            neighborhood=nb, area_m2=area or None,
            bedrooms=int(_num(r"(\d+)\s*qto", desc) or 0) or None,
            parking=int(_num(r"(\d+)\s*vaga", desc) or 0) or None,
            appraisal=parse_brl(g(c_appr)), price=parse_brl(g(c_price)),
            modality=g(c_mod) or "Venda Caixa",
            image=PHOTO.format(num.zfill(13)) if num else None,
            extra={"descricao": desc, "csv_date": age},
        ))
    return out
