"""Itaú - imóveis à venda / leilões (www.itau.com.br/imoveis-itau, /leiloes-imoveis/).

STATUS: blocked. Every itau.com.br URL (including /imoveis-itau and /leiloes-imoveis/)
answers Akamai "Access Denied" (HTTP 403) to plain HTTP clients AND to headless Chrome
(Playwright, channel="chrome"), so no listing data or API endpoint could be observed.
Itaú's catalogue lives at https://www.itau.com.br/imoveis-itau (?leilao=true for auctions);
bids happen on the partner auctioneer of each sale (2026 sales were run by e.g. Frazão
Leilões and Biasi Leilões), so those auctioneer sites are an alternative source.
fetch() raises SourceError so the pipeline reports the source as needing a real browser.
"""
from __future__ import annotations

from .base import SourceError, session

SOURCE = "Itaú Imóveis"
BROWSER_FILE = "leiloes-curitiba-itau.json"  # made by Claude in Chrome (BROWSER_PROMPTS.md)
URL = "https://www.itau.com.br/imoveis-itau"


def fetch() -> list[dict]:
    s = session()
    try:
        r = s.get(URL, timeout=30)
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"itau: {e}")
    if r.status_code != 200 or "Access Denied" in r.text[:500]:
        raise SourceError(f"itau: Akamai 'Access Denied' (HTTP {r.status_code}) - needs real browser")
    # The page was never reachable from a script, so its structure is unknown.
    raise SourceError("itau: page reachable but parser not implemented (structure unknown)")
