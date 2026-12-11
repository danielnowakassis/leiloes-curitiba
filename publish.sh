#!/usr/bin/env bash
# Update all sources, rebuild the site (docs/index.html) and push it to GitHub Pages.
#   ./publish.sh            full update
#   ./publish.sh mega caixa only some sources
set -e
cd "$(dirname "$0")"
.venv/bin/python update.py "$@"
git add docs/index.html data/listings.json data/geocode_cache.json
if git diff --cached --quiet; then
  echo "Nothing changed."
else
  git commit -q -m "Update listings $(date +%Y-%m-%d)"
  git push -q
  echo "Published. The site refreshes in about a minute."
fi
