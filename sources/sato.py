"""Sato Leilões (https://satoleiloes.com.br).

Laravel + Inertia/Vue site. The public JSON endpoint used by the home page,
    /api-publica/stale/dados-home-lotes?page=N   (15 lots per page, [] when done)
lists every open lot of the site. Its own state/city filter (imovel[estado]/[cidade])
relies on a per-auction "localidade" that is often unset, so it misses lots — we crawl
the full list instead (~250 lots), keep real-estate lots that look like apartments and
are not explicitly in another state, then read the lot JSON
    /api-publica/leiloes/{idLeilao}/lotes/{idLote}/dados-lote
whose HTML description carries an "Endereço:" line used to confirm the city.
(The /pesquisar page is behind a Cloudflare challenge; it is not used.)
"""
from __future__ import annotations

import html as htmllib
import re

from . import base


_PLURAL = re.compile(r"\b(apartamento|cobertura|kitnet|kitinete|studio|estudio|flat|duplex)(?:s|es)\b", re.I)


def _is_apt(*texts) -> bool:
    """base.is_apartment, also accepting plurals ('Apartamentos', 'Coberturas')."""
    return base.is_apartment(*[_PLURAL.sub(r"\1", t or "") for t in texts])

SOURCE = "Sato Leilões"
SITE = "https://satoleiloes.com.br"
LIST_API = SITE + "/api-publica/stale/dados-home-lotes"
LOT_API = SITE + "/api-publica/leiloes/{leilao}/lotes/{lote}/dados-lote"
HEADERS = {"Accept": "application/json", "Referer": SITE + "/"}

UF_RE = re.compile(r"[/\-–]\s*(AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO)\b")


def _text(h: str | None) -> str:
    t = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", h or "", flags=re.I)
    t = htmllib.unescape(re.sub(r"<[^>]+>", " ", t))
    t = t.replace("\xa0", " ")
    return "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in t.split("\n") if ln.strip())


def _dt(s: str | None) -> str | None:
    if not s:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})", s)
    return f"{m.group(1)}T{m.group(2)}" if m else None


def _f(v) -> float | None:
    try:
        x = float(v)
        return x if x > 0 else None
    except (TypeError, ValueError):
        return None


def _ufs(*texts) -> set[str]:
    out = set()
    for t in texts:
        out |= set(UF_RE.findall(t or ""))
    return out


def _image(lot: dict) -> str | None:
    for im in lot.get("imagens_lote") or []:
        arq = im.get("arquivo") or {}
        url = (arq.get("leilaoAbertoUrl") or {}).get("x2") or arq.get("signedUrl")
        if url:
            return url
    return None


def _area(desc: str, title: str) -> float | None:
    for pat in (r"[áa]rea\s+(?:privativa|[úu]til)(?:\s+real)?(?:\s+total)?\s*(?:de|:)?\s*([\d.]*\d(?:,\d+)?)\s*m",
                r"[áa]rea\s+(?:constru[íi]da|total)\s*(?:de|:)?\s*([\d.]*\d(?:,\d+)?)\s*m"):
        m = re.search(pat, desc, re.I)
        if m:
            a = base.parse_area(m.group(1) + " m2")
            if a:
                return a
    return base.parse_area(title)


def fetch() -> list[dict]:
    s = base.session()
    lots, seen = [], set()
    for page in range(1, 80):
        data = base.get(s, f"{LIST_API}?page={page}", headers=HEADERS, pause=0.7).json()
        if not data:
            break
        for x in data:
            if x.get("id") not in seen:
                seen.add(x.get("id"))
                lots.append(x)
    if not lots:
        raise base.SourceError("Sato: lot list came back empty")

    results = []
    for x in lots:
        try:
            if str(x.get("tipo_lote")) != "1" and not x.get("id_vistoria_imobiliaria"):
                continue  # not real estate
            title = x.get("titulo") or ""
            leilao = x.get("leilao") or {}
            local = leilao.get("descricao") or ""
            if not _is_apt(title):
                continue
            ufs = _ufs(title, local)
            if ufs and "PR" not in ufs and not base.is_curitiba(title, local):
                continue  # explicitly elsewhere

            lot_url = f"{SITE}/leiloes/{x['id_leilao']}/lotes/{x['id']}"
            try:
                det = base.get(s, LOT_API.format(leilao=x["id_leilao"], lote=x["id"]), headers=HEADERS).json()
            except (base.SourceError, ValueError):
                det = {}
            desc = _text(det.get("descricao") or x.get("descricao"))
            dleilao = det.get("leilao") or {}
            localidade = ((dleilao.get("localidade") or {}).get("nome")) or ""
            m = re.search(r"Endere[çc]o\s*:\s*(.+)", desc)
            endereco = m.group(1).strip().rstrip(".") if m else None

            if endereco:
                if not base.is_curitiba(endereco):
                    continue
            elif not base.is_curitiba(title, local, localidade):
                continue
            if not _is_apt(title, desc[:400]):
                continue

            # neighborhood: "..., Bairro – Curitiba/PR" or title "APARTAMENTO | BAIRRO/PR"
            neigh = None
            if endereco:
                mm = re.search(r",\s*([^,]+?)\s*[–\-]\s*Curitiba", endereco, re.I)
                if mm:
                    neigh = mm.group(1).strip()
            if not neigh:
                mm = re.search(r"\|\s*([^|/]+?)\s*/\s*PR\b", title)
                if mm and not base.is_curitiba(mm.group(1)):
                    neigh = mm.group(1).strip().title()
            address = endereco or (f"{neigh}, Curitiba - PR" if neigh else None)

            two = str(leilao.get("dois_leiloes")) == "1"
            first_price = _f(x.get("lance_inicial"))
            first_date = _dt(leilao.get("data_hora_inicio"))
            second_price = _f(x.get("lance_inicial_segundo_leilao")) if two else None
            second_date = _dt(leilao.get("data_hora_inicio_segundo_leilao")) if two else None

            appraisal = _f(x.get("avaliacao_comitente"))
            if not appraisal:
                ma = re.search(r"avalia[çc][ãa]o[^\n]{0,60}?R\$\s*([\d.]+,\d{2})", desc, re.I)
                appraisal = base.parse_brl(ma.group(1)) if ma else None

            tl = str(leilao.get("tipo_leilao"))
            status = ((x.get("status_lote") or {}).get("nome")) or None
            if tl == "1":
                modality = "Judicial"
            elif tl == "2" or "fiduci" in base.norm(title):
                modality = "Extrajudicial"
            elif status and "proposta" in base.norm(status) or str(leilao.get("venda_direta")) == "1":
                modality = "Venda Direta"
            else:
                modality = "Extrajudicial"

            beds = None
            mb = re.search(r"(\d+)\s*(?:\(\w+\)\s*)?(?:dormit[óo]rios?|quartos?|su[íi]tes?)", desc, re.I)
            if mb:
                beds = int(mb.group(1))
            park = None
            mp = re.search(r"(\d+)\s*(?:\(\w+\)\s*)?vagas?\b", title + "\n" + desc, re.I)
            if mp:
                park = int(mp.group(1))

            results.append(base.make_listing(
                source=SOURCE, url=lot_url, title=title, id=f"sato-{x['id']}",
                address=address, neighborhood=neigh, area_m2=_area(desc, title),
                bedrooms=beds, parking=park, appraisal=appraisal,
                first_date=first_date, first_price=first_price,
                second_date=second_date, second_price=second_price,
                modality=modality, status=status, image=_image(x),
                extra={
                    "leilao_id": x.get("id_leilao"),
                    "comitente": ((leilao.get("comitente") or {}).get("nome_fantasia")),
                    "lance_atual": _f(x.get("lanceAtual")),
                    "ocupacao": "Desocupado" if str((x.get("vistoria_imobiliaria") or {}).get("desocupado")) == "1" else None,
                    "tipo_leilao_raw": leilao.get("tipo_leilao"),
                    "description": desc[:600],
                },
            ))
        except Exception:
            continue
    return results
