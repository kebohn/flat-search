# Wohnungsradar Zürich

[App öffnen](https://kebohn.github.io/flat-search/) · [Läufe ansehen und starten](https://github.com/kebohn/flat-search/actions/workflows/scan.yml)

Die Suche erfasst Mietwohnungen in der Stadt Zürich mit **mindestens 5 Zimmern, ab 120 m² und bis CHF 4’000 im Monat**. Fehlt einer dieser Zahlenwerte, erscheint das Angebot nicht. Wenn nur der ausgeschriebene Preis bekannt ist, steht beim Inserat «Brutto prüfen». Wohnung, Fläche und Preis vor einer Bewerbung bestätigen.

## Betrieb

GitHub Actions prüft täglich um 07:15, 13:15 und 19:15 Uhr (Europe/Zurich) alle zehn konfigurierten Quellen. GitHub kann den Start verzögern. Bei einem manuellen Start über Run workflow wird sofort gesammelt. Ein Push der App oder des Workflows prüft die Quellen mit reduziertem Seitenumfang. GitHub Pages veröffentlicht den Branch gh-pages aus dem Stammverzeichnis. Dessen index.html lädt die aktuellen Daten direkt aus main über raw.githubusercontent.com. Bei Änderungen an docs/index.html die Oberfläche auch nach gh-pages übernehmen und die absolute Adresse für flats.json beibehalten.

Die statische App liegt in `docs/`. Der Workflow aktualisiert nur `docs/flats.json` mit gefilterten öffentlichen Inseratedaten und Quellenstatus. Ältere Stände bleiben in der Git-Historie. Die Merkliste liegt im lokalen Browser. Importdateien und das vollständige Archiv bleiben lokal.

## Abdeckung

- Flatfox liefert landesweite Seiten. Pro planmässigem Lauf werden bis zu 12 Seiten vom Listenende und 20 wechselnde ältere Seiten geprüft. Die Reihenfolge kann sich ändern.
- Home.ch und Alle-Immobilien prüfen in geplanten Läufen die ersten drei Seiten mit den vom Anbieter vorgesehenen Wartezeiten. Das kann rund 20 Minuten dauern. Bei Home.ch dient die auf die Stadt eingeschränkte Suche als Ortsnachweis, wenn nur die Strasse vorliegt. Bei den übrigen Quellen wird zusätzlich eine Zürcher Ortsangabe mit PLZ verlangt.
- Die weiteren Portale liefern jeweils die erste Suchseite. ImmoYou verlinkt die Suchseite, Einträge ohne Erstellungsdatum oder älter als 90 Tage werden verworfen. Bei Homegate, ImmoScout24, Comparis, Newhome, RealAdvisor und Immobilier.ch können Abruf oder Auswertung scheitern. Der Quellenstatus zählt auswertbare Inserate vor dem Kriterienfilter. Die App umgeht keine Sperren.
- 48 Stunden nach der letzten Sichtung verschwinden Einträge aus der Anzeige. Eine frühere Sichtung garantiert keine Verfügbarkeit. Der Filter entfernt ein erneut gesehenes Angebot sofort, wenn es die Kriterien nicht mehr erfüllt. Ähnliche Anzeigen mit übereinstimmender Strasse, Hausnummer, Fläche, Zimmerzahl und Miete werden gruppiert.

## Lokal testen

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest
python publish.py
python -m http.server 8000 -d docs
```

`python scan.py` erzeugt zusätzlich ein lokales Archiv und CSV unter data/. Lokale HTML- oder EML-Dateien mit direkten Inseratelinks sind unter import/Portalname/ möglich, etwa import/Comparis/. Der öffentliche Lauf liest keine lokalen Importe ein.
