#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if git rev-parse --git-dir >/dev/null 2>&1; then
 echo "Bitte in einem neuen Ordner ausserhalb anderer Git-Projekte starten."
 exit 1
fi
gh auth status || gh auth login --web
gh auth setup-git
git init -b main
git add projects.py test_projects.py listing_info.py quartiere.json test_listing_info.py locations.py test_locations.py rental_api.py test_rental_api.py extra.py test_extra.py test_coops.py coops.py push/package.json push/package-lock.json push/*.cjs docs/sw.js docs/alerts.js docs/index.html docs/flats.json publish.py portals.py scan.py test_scan.py README.md .gitignore sources.json requirements.txt .github/workflows/scan.yml start.sh
git -c user.name=Wohnungsradar -c user.email=wohnungsradar@users.noreply.github.com commit -m "Wohnungsradar Zürich"
gh repo create wohnungsradar-zh --private --source=. --remote=origin --push
sleep 5
gh workflow run scan.yml || echo "Ersten Lauf unter Actions > Wohnungsradar manuell starten."
