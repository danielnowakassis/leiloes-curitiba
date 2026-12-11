# Leilões de apartamentos · Curitiba

Collects apartment auctions in Curitiba-PR from several auctioneers and banks
and shows them on a map (`map.html`) with filters.

## Website

The map is published with GitHub Pages from `docs/index.html` and works on phones.
To refresh it, run on this computer:

    ./publish.sh          # update all sources, rebuild, commit and push

## Use (local)

    ./run.sh                      # update everything and open the map on http://localhost:8765
    .venv/bin/python update.py mega zuk   # update only some sources
    .venv/bin/python update.py --no-geocode

Then open `map.html` in a browser. It is one standalone file.

## Sites that need your browser

Caixa and a few others block scripts. `BROWSER_PROMPTS.md` has a ready-made
prompt for each one, to paste into Claude in Chrome. The resulting files land in
`~/Downloads` and the next `update.py` run imports them into `inbox/`.

## Files

- `sources/*.py`: one scraper per site, each returning the format in `sources/base.py`
- `geocode.py`: address to coordinates through OpenStreetMap Nominatim, cached in `data/geocode_cache.json`
- `data/listings.json`: the latest data. The map marks listings that are new since the last run.
- `template.html` → `map.html`: the map page

Locations are approximate when only the street or the neighborhood is known
(dashed markers). Always check the edital and matrícula before bidding.
