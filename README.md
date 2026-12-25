# Wohnungsradar Zürich

Erfasst Mietangebote für die Stadt Zürich. Der Bericht zeigt 5.5 Zimmer bis CHF 4’000 und Kandidaten ohne Preis. Das CSV enthält alle erkannten Zimmergrössen und Preise. Die Werte sind Hinweise aus den Suchseiten. Nebenkosten, Subventionierung, Befristung und Verfügbarkeit direkt beim Anbieter prüfen.

## In diesem Repository

Für einen lokalen Lauf das Repository klonen und die Python-Anleitung unten verwenden. Der Sammeljob in GitHub Actions läuft nur in privaten Repositories, weil er das Archiv im Repository speichert. In öffentlichen Repositories wird er übersprungen. Die lokalen Ordner `data/` und `import/` sind von Git ausgeschlossen.

## Optional ein eigenes privates Repository erstellen

In einem neuen Ordner ausserhalb bestehender Repositories entpacken. Git und GitHub CLI (gh) installieren. Im entpackten Projektordner mit Bash ausführen.

```bash
bash start.sh
```

Das Skript startet bei Bedarf den GitHub-Login, richtet gh als Git-Anmeldehilfe ein und erstellt im aktiven Konto das private Repository wohnungsradar-zh. Es lädt nur die Projektdateien hoch. Der erste Lauf startet über GitHub Actions. Falls nötig unter Actions → Wohnungsradar → Run workflow starten. Der Zeitplan läuft alle vier Stunden zur Minute 17. Unter Actions lässt er sich deaktivieren. Der Job benötigt Schreibzugriff auf den Standardbranch und verbraucht Actions-Minuten. Nur in privaten Repositories aktiv.

Nach dem ersten Lauf im Repo den Ordner **data** öffnen. GitHub zeigt dort den Bericht mit Quellenstatus und Links. Das Archiv bleibt in der Git-Historie, auch wenn ein Angebot verschwindet. Für ausschliesslich lokale Speicherung die folgende Variante verwenden.

## Lokal mit Python ab 3.11

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest
python scan.py
```

MAX_CHF steuert das Preislimit, PAGES die Anzahl Flatfox-Seiten (Standard 12). Beide sind Umgebungsvariablen. sources.json enthält die Startseiten. Bei weiteren Anbietern die Funktion parse in scan.py und die Tests ergänzen.

## Neu in Version 2

Die sechs ergänzten Portalparser in `portals.py` verarbeiten öffentlich gelieferte Inseratekarten mit direktem Link, Zimmerzahl und Zürcher PLZ plus Ortsname. Der Status meldet HTTP-Fehler separat. Ein fehlgeschlagener Abruf ist kein Beleg für einen leeren Markt. Für Homegate, ImmoScout24 und Comparis wurden Linkformen und Textanordnung anhand von öffentlich sichtbaren Inseraten geprüft. Die drei weiteren Formate sind vorläufig. Der Scanner umgeht keine Zugriffssperren.

### Lokale Dateien ergänzen

Speichere eine Suchergebnisseite mit sichtbaren Inseraten als HTML oder exportiere eine Suchabo-Mail im EML-Format mit HTML-Inhalt. Lege diese im passenden Unterordner ab, zum Beispiel `import/Comparis/abo.eml` oder `import/Homegate/suche.html`. Weitere Ordnernamen sind `ImmoScout24`, `Newhome`, `Immobilier` und `RealAdvisor`. Starte danach `python scan.py`. Bei identischer URL haben Online-Daten Vorrang. Falls der Online-Abruf scheitert, werden die lokalen Dateien trotzdem verarbeitet. Nur direkte Links und unterstützte Kartenformate sind auswertbar. Reine Textmails und Weiterleitungslinks funktionieren nicht. Es gibt keinen automatischen Postfachzugriff.

Verschiebe verarbeitete Dateien nach dem Lauf aus dem Importordner, sonst werden sie wieder eingelesen. Die Originaldateien werden von Git ignoriert. Das private GitHub-Repository enthält nur den Code beim Start. Die GitHub-Läufe sehen keine lokalen Importdateien. Die archivierten Datensätze können bei manueller Übernahme des data-Ordners im Repo erscheinen.

### Bestehendes Projekt aktualisieren

Ersetze im bestehenden Projekt scan.py, test_scan.py, .gitignore, README.md und start.sh und füge portals.py hinzu. Behalte deinen data-Ordner und eigene Anpassungen an sources.json. Für eine Neuinstallation gilt die Anleitung oben.

## Abdeckung

- Flatfox liefert bei dieser Abfrage schweizweite Daten. Der Scanner liest bis zu 1’200 Einträge vom Listenende und filtert nach Stadt, Miete und Wohnung. Die Sortierung kann sich ändern.
- Home.ch und Alle-Immobilien wechseln alle vier Stunden zwischen den ersten drei Seiten, mit einem Seitenabruf pro Lauf. ImmoYou liefert die erste Seite mit interner ID und Suchseitenlink. Die Daten können stark veraltet sein.
- Homegate, ImmoScout24, Comparis, Newhome, RealAdvisor und Immobilier sind experimentell. Beim ersten Test lieferten sie keine auswertbaren Seiten. Einige Inserate erscheinen indirekt über Home.ch. Die Parser erkennen nur bestimmte Link- und Textmuster. JavaScript, Anmeldungen oder Zugriffssperren können die Abdeckung einschränken. Vor dem Betrieb die Nutzungsbedingungen der Quellen prüfen. Unerwünschte Quellen aus sources.json entfernen.
- Nur die im jeweiligen Lauf gesehenen Angebote stehen im Bericht. Das Archiv führt je URL den letzten Stand und die erste und letzte Sichtung in UTC. Der Bericht gruppiert mögliche Dubletten mit gleicher Strasse samt Hausnummer, Fläche und Preis. Das CSV behält unterschiedliche Links. Eine fehlende Sichtung belegt keine Vermietung.
- **Neu** bedeutet erstmals vom Skript gesehen. Der Bericht kann auch subventionierte Wohnungen oder Tauschangebote enthalten. Die automatische Erkennung von Bedingungen ist unvollständig.
