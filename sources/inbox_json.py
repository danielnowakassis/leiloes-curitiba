"""Listings collected by hand / by Claude in Chrome, dropped as JSON into inbox/.

Any inbox/*.json file holding a list of objects is imported. Each object should use the
same keys as base.make_listing (at least: source, url, title, and address or lat/lon).
See BROWSER_PROMPTS.md for the prompts that produce these files.
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path

from .base import is_apartment, is_curitiba, make_listing, parse_area, parse_brl

SOURCE = "Inbox (browser)"
INBOX = Path(__file__).resolve().parent.parent / "inbox"
_KEYS = set(inspect.signature(make_listing).parameters)
_MONEY = {"appraisal", "price", "first_price", "second_price"}


def fetch() -> list[dict]:
    out = []
    for f in sorted(INBOX.glob("*.json")):
        try:
            items = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"   ! {f.name}: unreadable JSON ({e})")
            continue
        if isinstance(items, dict):
            items = items.get("listings") or items.get("items") or []
        for it in items:
            if not isinstance(it, dict) or not it.get("url"):
                continue
            kw = {k: v for k, v in it.items() if k in _KEYS}
            for k in _MONEY & kw.keys():
                kw[k] = parse_brl(kw[k])
            if isinstance(kw.get("area_m2"), str):
                kw["area_m2"] = parse_area(kw["area_m2"] + " m2")
            kw.setdefault("source", f.stem)
            kw.setdefault("title", kw.get("address") or kw["url"])
            if not is_curitiba(kw.get("city"), kw.get("address"), kw.get("title")):
                continue
            if not is_apartment(kw.get("property_type"), kw.get("title")):
                continue
            try:
                out.append(make_listing(**kw))
            except (TypeError, ValueError):
                continue
    return out
