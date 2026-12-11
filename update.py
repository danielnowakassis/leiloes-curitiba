#!/usr/bin/env python3
"""Collect Curitiba apartment auctions from every source and build map.html.

    .venv/bin/python update.py                 # all sources
    .venv/bin/python update.py mega caixa      # only these modules
    .venv/bin/python update.py --no-geocode    # skip geocoding new addresses
"""
from __future__ import annotations

import importlib
import json
import pkgutil
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import sources
from geocode import geocode_all

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "listings.json"
TEMPLATE = ROOT / "template.html"
OUT = ROOT / "map.html"
SKIP = {"base"}


def download_dirs() -> list[Path]:
    """~/Downloads plus wherever Chrome is set to save downloads."""
    import subprocess
    dirs = [Path.home() / "Downloads"]
    try:
        xdg = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True).stdout.strip()
        if xdg:
            dirs.append(Path(xdg))
    except OSError:
        pass
    for prefs in (Path.home() / ".config/google-chrome").glob("*/Preferences"):
        try:
            d = json.loads(prefs.read_text(encoding="utf-8")).get("download", {}).get("default_directory")
            if d:
                dirs.append(Path(d))
        except (OSError, ValueError):
            pass
    seen, out = set(), []
    for d in dirs:
        if d.is_dir() and d.resolve() not in seen:
            seen.add(d.resolve())
            out.append(d)
    return out


def import_downloads() -> None:
    """Copy browser-made files from ~/Downloads into inbox/ (newest copy wins).

    Lista_imoveis_PR*.csv        -> inbox/Lista_imoveis_PR.csv   (Caixa)
    leiloes-curitiba-<site>*.json -> inbox/leiloes-curitiba-<site>.json
    """
    import re
    import shutil
    inbox = ROOT / "inbox"
    inbox.mkdir(exist_ok=True)
    pick: dict[str, Path] = {}
    files = [f for d in download_dirs() for f in d.iterdir() if f.is_file()]
    for f in files:
        if re.match(r"Lista_imoveis_PR.*\.csv$", f.name, re.I):
            target = "Lista_imoveis_PR.csv"
        elif m := re.match(r"(leiloes-curitiba-[\w-]+?)(?: ?\(\d+\))?\.json$", f.name):
            target = m.group(1) + ".json"
        else:
            continue
        if target not in pick or f.stat().st_mtime > pick[target].stat().st_mtime:
            pick[target] = f
    for target, f in pick.items():
        dest = inbox / target
        if not dest.exists() or f.stat().st_mtime > dest.stat().st_mtime:
            shutil.copy2(f, dest)
            print(f"   imported {f.name} -> inbox/{target}")


FILL = ("first_date", "first_price", "second_date", "second_price", "area_m2", "bedrooms",
        "parking", "appraisal", "status", "image", "neighborhood")


def _merge(into: dict, dup: dict) -> None:
    """Fill fields the kept listing lacks from its duplicate, and remember the other link."""
    for f in FILL:
        if into.get(f) in (None, "") and dup.get(f) not in (None, ""):
            into[f] = dup[f]
    also = into.setdefault("extra", {}).setdefault("also_on", [])
    if dup["url"] not in [x["url"] for x in also]:
        also.append({"source": dup["source"], "url": dup["url"]})


def drop_cross_source_duplicates(listings: list[dict]) -> list[dict]:
    """The same lot often appears on the auctioneer's site AND on an aggregator / bank
    site. Keep one (prefer a direct scraper over the leilaoimovel aggregator) and fill its
    missing fields (e.g. auction dates, which the Caixa CSV lacks) from the duplicate.
      - aggregator copy of a Caixa lot: its URL carries the Caixa property number
      - otherwise: same exact spot + similar area + similar price"""
    import re

    def close(a, b, tol):
        return a is None or b is None or abs(a - b) <= tol * max(a, b)

    def rank(l):  # lower = preferred
        s = l["source"].lower()
        return 2 if s.startswith("leilão imóvel") else 1 if l.get("geo_precision") == "site" else 0

    caixa = {l["id"][6:].lstrip("0"): l for l in listings if l["id"].startswith("caixa-")}
    keep: list[dict] = []
    for l in sorted(listings, key=rank):
        match = None
        if not l["id"].startswith("caixa-"):
            match = next((caixa[n.lstrip("0")] for n in re.findall(r"\d{8,13}", l["url"])
                          if n.lstrip("0") in caixa), None)
        if match is None and l.get("geo_precision") in ("site", "address"):
            match = next((k for k in keep
                          if k.get("geo_precision") in ("site", "address") and k["source"] != l["source"]
                          and abs(k["lat"] - l["lat"]) < 2e-4 and abs(k["lon"] - l["lon"]) < 2e-4
                          and close(k.get("area_m2"), l.get("area_m2"), .03)
                          and close(k.get("price"), l.get("price"), .05)), None)
        if match is not None:
            _merge(match, l)
            print(f"   merged duplicate: {l['source']} -> {match['source']} · {match['title'][:50]}")
        else:
            keep.append(l)
    for k in keep:  # recompute discount / price if merging brought appraisal or dates
        if k.get("appraisal") and k.get("price"):
            k["discount_pct"] = round(100 * (1 - k["price"] / k["appraisal"]), 1)
    return keep


def source_modules(only: list[str]) -> list[str]:
    names = sorted(m.name for m in pkgutil.iter_modules(sources.__path__) if m.name not in SKIP)
    return [n for n in names if not only or n in only]


def main(argv: list[str]) -> int:
    only = [a for a in argv if not a.startswith("-")]
    now = datetime.now().strftime("%Y-%m-%dT%H:%M")
    prev, prev_status = {}, []
    if DATA.exists():
        old = json.loads(DATA.read_text(encoding="utf-8"))
        prev = {l["id"]: l for l in old.get("listings", [])}
        prev_status = old.get("status", [])

    import_downloads()
    listings, status = [], []
    for name in source_modules(only):
        mod = importlib.import_module(f"sources.{name}")
        label = getattr(mod, "SOURCE", name)
        t0 = time.time()
        print(f"-> {label} ...", flush=True)
        try:
            got = mod.fetch()
            listings += got
            status.append({"source": label, "ok": True, "count": len(got), "secs": round(time.time() - t0)})
            print(f"   {len(got)} apartments")
        except Exception as e:  # one broken site must not stop the others
            msg = str(e) or e.__class__.__name__
            status.append({"source": label, "ok": False, "error": msg[:200], "count": 0,
                           "browser_file": getattr(mod, "BROWSER_FILE", None)})
            print(f"   FAILED: {msg[:200]}")
            if "--debug" in argv:
                traceback.print_exc()

    # Partial run: keep listings from sources that weren't run this time
    if only:
        ran = {s["source"] for s in status}
        listings += [l for l in prev.values() if l["source"] not in ran]
        status += [s for s in prev_status if s["source"] not in ran]

    # A site that blocks scripts is fine if a browser file (inbox) supplied its listings
    for s in status:
        n = sum(1 for l in listings if l["source"] == s["source"])
        bf = s.pop("browser_file", None)
        if not s["ok"] and (n or (bf and (ROOT / "inbox" / bf).exists())):
            s.update(ok=True, count=n, note="from browser file (inbox)")

    uniq = {}
    for l in listings:
        uniq.setdefault(l["id"], l)
    listings = list(uniq.values())

    for l in listings:
        p = prev.get(l["id"])
        l["first_seen"] = (p or {}).get("first_seen", now)
        if p and p.get("lat") and not l.get("lat") and p.get("address") == l.get("address"):
            l["lat"], l["lon"], l["geo_precision"] = p["lat"], p["lon"], p.get("geo_precision")
        if p and p.get("price") and l.get("price") and p["price"] != l["price"]:
            l["previous_price"] = p["price"]

    if "--no-geocode" not in argv:
        print(f"-> geocoding {sum(1 for l in listings if not l.get('lat'))} addresses (1/s, cached)")
        geocode_all(listings)

    listings = drop_cross_source_duplicates(listings)

    payload = {"generated": now, "status": status, "listings": listings}
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    html = TEMPLATE.read_text(encoding="utf-8").replace(
        "/*__DATA__*/null", json.dumps(payload, ensure_ascii=False).replace("</", "<\\/"))
    OUT.write_text(html, encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)           # GitHub Pages serves docs/
    (ROOT / "docs" / "index.html").write_text(html, encoding="utf-8")

    on_map = sum(1 for l in listings if l.get("lat"))
    print(f"\nDone: {len(listings)} apartments ({on_map} on the map) -> {OUT}")
    for s in status:
        print(f"   {'ok ' if s['ok'] else 'ERR'} {s['source']:<22} {s['count']:>4}"
              + ("" if s["ok"] else f"   {s['error']}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
