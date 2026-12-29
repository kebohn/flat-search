# Wohnungsradar Zürich

[App öffnen](https://kebohn.github.io/flat-search/) · [Läufe ansehen und starten](https://github.com/kebohn/flat-search/actions/workflows/scan.yml)

Die Suche erfasst Mietwohnungen in der Stadt Zürich mit **mindestens 5 Zimmern, ab 120 m² und bis CHF 4’000 im Monat**. Fehlt einer dieser Zahlenwerte, erscheint das Angebot nicht. Wenn nur der ausgeschriebene Preis bekannt ist, steht beim Inserat «Brutto prüfen». Wohnung, Fläche und Preis vor einer Bewerbung bestätigen.

## Betrieb

GitHub Actions prüft täglich um 07:15, 13:15 und 19:15 Uhr (Europe/Zurich) 119 konfigurierte Quellen (davon 64 Genossenschaftsseiten und 10 Neubauquellen). GitHub kann den Start verzögern. Bei einem manuellen Start über Run workflow wird sofort gesammelt. Ein Push der App oder des Workflows prüft die Quellen mit reduziertem Seitenumfang. GitHub Pages veröffentlicht den Branch gh-pages aus dem Stammverzeichnis. Dessen index.html lädt die aktuellen Daten direkt aus main über raw.githubusercontent.com. Bei Änderungen an docs/index.html die Oberfläche auch nach gh-pages übernehmen und die absolute Adresse für flats.json beibehalten.

Die statische App liegt in `docs/`. Der Workflow aktualisiert nur `docs/flats.json` mit gefilterten öffentlichen Inseratedaten und Quellenstatus. Ältere Stände bleiben in der Git-Historie. Die Merkliste liegt im lokalen Browser. Importdateien und das vollständige Archiv bleiben lokal.

## Abdeckung

- Flatfox liefert landesweite Seiten. Geplante Läufe prüfen die erste Seite und danach alle übrigen Seiten vom Listenende aus. Nach 20 Minuten endet der Abruf. Der Status nennt die Zahl geprüfter Seiten. Die Reihenfolge kann sich ändern.
- Home.ch und Alle-Immobilien prüfen in geplanten Läufen die ersten drei Seiten mit den vom Anbieter vorgesehenen Wartezeiten. Das kann rund 20 Minuten dauern. Bei Home.ch dient die auf die Stadt eingeschränkte Suche als Ortsnachweis, wenn nur die Strasse vorliegt. Rentumo muss in der Ortsangabe genau Zürich sowie eine erkennbare Strasse mit Hausnummer im Inserat liefern. Bei den übrigen Quellen wird zusätzlich eine Zürcher Ortsangabe mit PLZ verlangt.
- ImmoStreet liefert bis zu drei Seiten mit direkten Inseratelinks. Gleiche Links werden ohne Trackingparameter zusammengeführt. Die App zeigt die beteiligten Portale und zählt pro Portal die auch anderswo gefundenen Links vor dem Filter. Eine erkennbare Befristung auf einem Portal schliesst den Link im gesamten Lauf aus.
- Bei regulären Läufen werden bis zu sieben Seiten Lookmove, sechs UrbanHome, fünf iCasa sowie je drei Rentumo und Rentola geprüft. Rentola erfordert eine Bestätigung der Zimmerzahl im Link. Der Zugriff auf Kontaktdaten kann ein Abo erfordern. ImmoMailing, Walde und Regimo Zürich werden auf der ersten Seite geprüft.
- Tutti und Anibis prüfen jeweils bis zu zwölf Übersichten und 60 Detailseiten. Ron Orp lädt den öffentlichen Zürcher Wohnungsmarkt mit Chrome und Playwright. Tauschwohnung.com prüft bis zu 60 Übersichten und 60 passende Detailseiten. Nur Angebote mit prüfbarer Bruttomiete kommen von dort in die Liste. Bei reinem Kreisbezug entfällt der Kartenpunkt. ImmoYou verlinkt die Suchseite, Einträge ohne Erstellungsdatum oder älter als 90 Tage werden verworfen. Bei Homegate, ImmoScout24, Comparis, Newhome, RealAdvisor und Immobilier.ch können Abruf oder Auswertung scheitern. Der Quellenstatus zählt auswertbare Inserate vor dem Kriterienfilter. Die App umgeht keine Sperren.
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

## Browser-Push einrichten

In der [App](https://kebohn.github.io/flat-search/) auf **Push einrichten** und **Push aktivieren** tippen. Benachrichtigungen erlauben, den privaten Code kopieren und als [Repository-Secret WEB_PUSH](https://github.com/kebohn/flat-search/settings/secrets/actions/new) speichern. Der Code enthält das Browser-Abo und den zugehörigen privaten VAPID-Schlüssel. Er wird im Browser erzeugt. Weder öffentlich teilen noch als Datei oder Variable im Repository speichern. Für dieses Setup ist jeweils ein Browser aktiv. Nach einer Neuregistrierung das Secret aktualisieren.

Für einen Test im Workflow Wohnungsradar unter **Run workflow** auf main die Option **Nur Push testen** wählen. Die lokale Testmeldung nach der Browserfreigabe bestätigt lediglich die Anzeige auf dem Gerät. Bei neuen Treffern sendet der Workflow eine Sammelmeldung. Inserate, die nach mehr als 48 Stunden wieder auftauchen, können erneut als neu gelten. Ohne WEB_PUSH läuft die Suche weiter. Zum Abschalten das Abo in der App deaktivieren und das Secret löschen.

Erkannte Befristungen und Zwischenmieten werden ausgeschlossen. Bei Rentumo prüft der Radar zusätzlich bis zu zwölf öffentliche Detailbeschreibungen pro Lauf. Unsichere Hinweise im Text und fehlende Rentumo-Detailtexte werden gekennzeichnet. Wenn eine Befristung nur im vollständigen Inserat steht und auf der Suchseite fehlt, kann das Angebot trotzdem erscheinen.

## Genossenschaften und weitere Quellen

Die Datei coops.py enthält 86 Quellen, darunter 64 Genossenschaftsseiten. Eingebettete Angebote von Homegate und ImmoScout24 werden über die Portalabfragen erfasst, soweit verfügbar. Die Quellenseiten melden separat, wenn nur ein eingebettetes Suchfenster erkannt wurde. Wohnschaft, Genossenschaffen, die Stiftung PWG und die Stadt Zürich ergänzen die Suche. Bei Flatfox markiert der Anbietername erkennbare Genossenschaften.

Die App verlinkt die Quellen mit ihrem letzten Abrufstatus. Wohnschaft wird auf der Stadtseite nach öffentlichen Inseraten durchsucht. Bei Genossenschaffen sind nur sichtbare Eckdaten berücksichtigt. Als offline markierte Objekte werden verworfen. Der Anbieter kann für den Direktlink ein Abo verlangen. Bei mehreren Wohnungen auf einer Anbieterübersicht führt der Link zur Übersicht. Bei der PWG fallen Nebenobjekte und Gewerbe weg.

Für die direkten Genossenschaftsseiten sind teils noch keine echten Wohnungskarten verfügbar gewesen. Der Parser versucht einzelne, eindeutig lesbare HTML-Angebote mit Ortsangabe, Preis, Fläche und Zimmerzahl zu erfassen. PDF-Anhänge, Mitgliederbereiche und dynamisch nachgeladene Angebote sind nicht abgedeckt. Ein leerer Bericht bedeutet darum nicht zwingend, dass es keine Angebote gibt. «Weitere Bewerbungswege» enthält Direktlinks. Alle aufgenommenen Angebote durchlaufen dieselben Filter und die bestehende Push-Logik.

## Optionale Such-APIs

Unter [Actions-Secrets](https://github.com/kebohn/flat-search/settings/secrets/actions) jeweils ein Repository-Secret hinterlegen. Beide Zugänge funktionieren unabhängig voneinander. Schlüssel gehören weder in Dateien noch in die öffentliche Web-App.

| Secret | Suchen |
| --- | --- |
| `SCRAPPA_API_KEY` | [Homegate](https://scrappa.co/docs/homegate-api/homegate_search) und [ImmoScout24 Schweiz](https://scrappa.co/docs/immoscout24-ch-api/immoscout24_ch_search) |
| `APISH_KEY` | [Comparis](https://api.sh/docs/comparis-search) |

Der Workflow reicht die Schlüssel nur beim ersten Versuch eines planmässigen Laufs an die Suche weiter. Pushes, manuelle Läufe und Wiederholungen verwenden den Webseitenabruf. Die APIs folgen gemeldeten Folgeseiten bis zum konfigurierbaren Limit API_MAX_PAGES (Standard 10 pro Portal und Lauf). Die Höchstwerte bei drei Läufen pro Tag und 31 Tagen sind 1’860 Scrappa-Aufrufe und 930 API.SH-Aufrufe. Nur tatsächlich angeforderte Seiten verursachen Abrufe. Bei Fehlern, wiederholten Seiten oder Erreichen des Limits bleiben bereits abgerufene Angebote erhalten. Anbieterpreise können sich ändern. Diese Begrenzung gilt nur für die geplanten Läufe dieses Projekts. Lokal verwendet `python publish.py` explizit gesetzte Umgebungsvariablen bei jedem Start.

Der Quellenstatus zeigt die verwendete API und gegebenenfalls den Rückfall auf die Webseite. Fehlende Schlüssel, Fehler und nicht auswertbare Antworten verhindern die anderen Suchen nicht. Eine erfolgreiche leere Suche löst keinen zweiten Abruf aus. Fehlende oder unklare Angaben können dazu führen, dass Inserate fehlen. Eine Befristung lässt sich nur erkennen, wenn sie in den Suchdaten steht. Veröffentlicht werden die bisherigen Eckdaten und Inseratelinks, keine Rohantworten, Bilder oder Kontaktfelder.

## Lage, Bezug und Mietbedingungen

Die Lage-Tags verwenden die [statistischen Quartiere der Stadt Zürich](https://data.stadt-zuerich.ch/dataset/geo_statistische_quartiere). Die Datei `quartiere.json` enthält die 34 vereinfachten Polygone aus dem städtischen WFS-Layer `adm_statistische_quartiere_v` in EPSG 4326, Stand Dezember 2026. Koordinaten sind in Millionsteln eines Grads gespeichert. Bei einer reinen PLZ wird die Zuordnung des PLZ-Mittelpunkts mit ≈ markiert.

Die App unterscheidet das Publikationsdatum vom ersten Auftauchen beim Portal und der ersten Erfassung im Radar. Bei mehreren Quellen gilt das früheste bekannte Publikationsdatum. «Bezug offen» bedeutet, dass kein Termin erkannt wurde.

Ausdrückliche Befristungen in den erfassten Angaben werden ausgefiltert. Tauschwohnungen bleiben mit einem Hinweis sichtbar. Die optionale OCR liest eingeblendete Schrift auf bis zu zwölf zugänglichen Bildern pro Link und maximal 48 neuen Bildern pro Lauf mit einem Zeitbudget von vier Minuten. Sie verwendet Tesseract mit den Sprachdaten Deutsch und Englisch. Nur ausgewählte Bildserver werden abgefragt. Der Feed speichert Prüfsummen und erkannte Merkmale, keine Bilder oder Bildtexte. Eindeutige Tauschschriftzüge führen zum Tausch-Tag, schwächere Signale zum Bildhinweis. Ein fehlender Hinweis garantiert weder einen unbefristeten Vertrag noch eine Vermietung ohne Tausch.

## Neubauprojekte

Die [Projektansicht](https://kebohn.github.io/flat-search/#neubau) zeigt Mietprojekte in der Stadt Zürich mit angekündigten Wohnungen ab fünf Zimmern und einem voraussichtlichen Bezug in den kommenden zwei Jahren. Bei ungenauen Zeitangaben wird ein Projekt berücksichtigt, sobald sich der genannte Zeitraum mit dem Suchfenster überschneidet. Etappen mit eigenem Wohnungsmix und Bezugstermin werden einzeln geprüft. Die Marker zeigen eine Orientierung im Gebiet. Vormerkungen sind keine Zusage einer freien Wohnung. Geschlossene Bewerbungsfenster stehen, soweit erkennbar, am Ende.

Die Quellen in `projects.py` umfassen direkte Projektseiten, zwei Vorankündigungen auf Erstbezug und den Projektkatalog von Wohnmaulwurf. Zusätzlich durchsucht der Radar Neubauprojekte.ch und Erstbezug.ch automatisch nach Zürcher Mietprojekten mit mindestens fünf Zimmern (je bis zu acht Übersichten und 18 Detailseiten). Die Projektansicht fasst gleiche Titel mit gleichem Kreis und Bezugsbeginn aus den beiden Katalogen zusammen. Dort können auch bisher unbekannte Zürcher Projekte mit passendem Zimmerangebot hinzukommen. Bei Ausfällen bleiben frühere Ergebnisse für höchstens sieben Tage als veraltet markiert. Die Abdeckung ist nicht vollständig. Ein Projekt kann auf mehreren Seiten vorkommen.

Die Daten stehen in `projects` getrennt von `items`. Projekthinweise brauchen keine bestätigte Fläche oder Miete und lösen keinen Wohnungs-Push aus. Die bestehende Wohnungsliste behält ihre Filter und zeigt bei passenden Hinweisen den Neubau-Tag.

## Zusätzliche Quellen und Dokumente

- Das öffentliche WBG-Zürich-Verzeichnis wird monatlich neu ausgewertet. Sitz oder Wohnungsstandort Zürich reicht für einen Hinweis. Zusätzliche Domains erscheinen unter «Weitere Wohnbauträger». Erst nach fachlicher Prüfung wird eine Domain in coops.py für direkte Abrufe freigeschaltet. Pro Genossenschaft kann der Suchlauf einer weiteren Angebotsseite derselben Domain folgen.
- Helvetia, BVK, Mobimo, BG Zurlinden und ImmoSky verwenden Chrome. Es werden nur die geladenen Karten ausgewertet. Die Abdeckung ist unvollständig. Einzelne Seiten zeigen nur Bewerbungsformulare oder verweisen auf andere Portale. Die Quellenansicht unterscheidet Status, erkannte Treffer und exklusive Treffer im aktuellen Lauf anhand der Wohnungs-ID.
- Bei Vermietungsseiten und einzelnen Neubauprojekten werden bis zu zwei verlinkte Mietlisten oder Grundriss-PDFs derselben Domain geprüft. Grenzen sind 6 MB und 20 Seiten je PDF. Erkannt werden Textzeilen oder eindeutig beschriftete Tabellen mit Strasse, Hausnummer, Zürcher PLZ, Zimmerzahl, Fläche und Bruttomiete. Rein grafische Pläne und Scans werden ausgelassen.
- Unter «Newsletter prüfen» kann man Text einfügen oder eine TXT-Datei auswählen. Je Angebot ein Absatz, getrennt durch Leerzeilen. Beispiel: Musterweg 3, 8048 Zürich 5½ Zimmer 125 m² Bruttomiete CHF 3’800 https://example.ch/wohnung/123. Ein einzelner öffentlicher HTTPS-Link mit .ch-Domain ohne Parameter ist nötig. Kein Postfachzugriff. Der Import läuft im Tab und verschwindet beim Neuladen. Die normale Merkfunktion speichert bei Verwendung eine lokale Kennung.
- Bereits eingerichteter Browser-Push berücksichtigt auch neue oder wieder geöffnete Neubauprojekte. Solche Hinweise sind keine bestätigten Mietangebote. Hinweisen aus dem WBG-Verzeichnis und privaten Newsletter-Importen folgt kein Push.

### JavaScript-Seiten

Newhome lädt die Suchseite in Chrome und prüft die geladenen Inseratekarten nach drei Scrollvorgängen. Bei einer Sicherheitsprüfung oder einem HTTP-Fehler bricht der Browser ab. Die Quellenansicht zeigt den Grund an. Die BG Zurlinden erhält bis zu 75 Sekunden für die nachgeladenen Angebote. Die Auswertung beschränkt sich auf die Angebotskarten und unterscheidet reine Gewerbe- oder Parkplatzangebote von einem fehlgeschlagenen Abruf.

## Optionales Suchabo-Postfach

[Einrichtungsseite](https://kebohn.github.io/flat-search/postfach.html) öffnen und einen zufälligen Zugang erzeugen. Die Seite ruft die Registrierungs-API nicht selbst auf. Den kopierten JSON-Zugang ausschliesslich als [Actions-Secret](https://github.com/kebohn/flat-search/settings/secrets/actions/new) namens `RADAR_MAIL_TM` speichern. Nur der zufällige Adressname und eine unabhängige Zuordnungs-ID bleiben im lokalen Browserspeicher. Die Einrichtungsseite bis zur Bestätigung offen lassen, da das Passwort beim Neuladen verloren geht und GitHub Secrets nicht wieder ausgibt.

Der [Workflow Suchabo-Postfach](https://github.com/kebohn/flat-search/actions/workflows/postfach.yml) prüft um 05:35, 11:35 und 17:35 Uhr Schweizer Zeit, ob noch ein Postfach eingerichtet werden muss. Ein manueller Start ist jederzeit möglich. Ohne Secret wird kein Konto angelegt. Hat [DuckMail](https://www.duckmail.sbs/en/api-docs) keine aktive öffentliche Domain, bleibt die Einrichtung offen. Nach erfolgreicher Anmeldung speichert der Workflow ausschliesslich die Domain und die Zuordnungs-ID in docs/mail-domain.json. Bei schon eingerichtetem Zugang findet keine automatische Rotation statt.

Der manuell startbare Workflow «Newhome Suchabo» kann das kostenlose Formular mit der Adresse des Postfachs ausfüllen. Beim Test hat Newhome den Formularabruf mit HTTP 403 abgewiesen. Ein funktionierendes Postfach allein bedeutet kein aktives Abo.

Auf demselben Gerät im gleichen Browser den Status prüfen, die bestätigte Adresse kopieren und bei Newhome das Suchabo einrichten. Eine eventuell nötige Bestätigung erfolgt durch den Nutzer. Die Postfachprüfung im Browser erfordert direkten Zugriff auf DuckMail. Das Postfach nur für Suchabos verwenden.

Im ersten Versuch der drei geplanten Läufe liest ein separater Schritt die ersten zwei Nachrichtenseiten und berücksichtigt Newhome-Mails der letzten 24 Stunden. Keine Weiterleitung, keine automatisch geöffneten Bestätigungslinks. Die Adresse wird ohne automatisches Ablaufdatum angelegt. Der bestehende Secret-Name bleibt erhalten. Das DuckMail-Passwort wird mit einem eigenen HMAC-Kontext abgeleitet. Nachrichten werden als nicht vertrauenswürdig behandelt. Die Absenderprüfung ist kein Echtheitsnachweis. Nur eindeutig lesbare Wohnungsdaten mit direktem Newhome-Link ohne Parameter werden übernommen. Reine Trackinglinks, abweichende Mailvorlagen oder unvollständige Daten können zu fehlenden Treffern führen. Für die Webansicht gelten die bestehenden Dubletten- und Zeitfilter. Ohne Secret oder bei Ausfall des Postfachs arbeitet die normale Portalsuche weiter.

Zum Abschalten das Secret entfernen. Das löscht weder das DuckMail-Konto noch das Suchabo beim Anbieter.
