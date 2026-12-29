"""Public rental pages. No login, redacted data or private application links."""

import re
from hashlib import sha256
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup

DIRECT = {
    "BSH Höngg": "https://bsh-zuerich.ch/interessentinnen/",
    "BG Halde": "https://www.bg-halde.ch/externe-mietinteressenten/anmeldung-fuer-eine-wohnung-/-wartelisten",
    "BG Heimet": "https://www.bgh.ch/",
    "BG Im Gut": "https://www.baugig.ch/",
    "EBA Zürich-Altstetten": "https://www.eba-zuerich.ch/vermietung.php",
    "BG Luegisland": "https://bg-luegisland.ch/downloads/",
    "Herzetappe 10": "https://herzetappe10.ch/index.php/de/mieten.html",
    "BG Kyburg": "https://bgkyburg.ch/vermietung/",
    "BG Werdmühle": "https://bg-werdmuehle.ch/",
    "BG Riesbach": "https://gbriesbach.ch/",
    "BG St. Jakob": "https://bgsj.ch/",
    "Genossenschaft Dreieck": "https://genossenschaftdreieck.ch/",
    "BEP Zürich": "https://bep-zuerich.ch/de/freie-wohnungen",
    "BG Zurlinden": "https://www.bgzurlinden.ch/freie-mietobjekte",
    "GEWOBAG": "https://www.gewobag.ch/",
    "Kalkbreite": "https://www.kalkbreite.net/genossenschaft",
    "GBL": "https://www.gbl.ch/freie-objekte.php",
    "EBG Dreispitz": "https://www.ebg-dreispitz.ch/freie-wohnungen/",
    "Baufreunde": "https://baufreunde.ch/vermietung/",
    "BG Frohheim": "https://bgf.zuerich/freiemietobjekte/",
    "WSGZ": "https://wsgz.ch/de/Rund-ums-Mieten",
    "Habitat 8000": "https://www.habitat8000.ch/freie-objekte/",
    "Neubühl": "https://neubuehl.ch/kontakt/wohnungssuche/",
    "GBZ 2": "https://gbz2.ch/liegenschaften/vermietung/",
    "Röntgenhof": "https://www.roentgenhof.ch/wohnen/freie-wohnungen/",
    "BG GISA": "https://www.bg-gisa.ch/wohnungen",
    "BGNZWO": "https://bgnzwo.ch/de/vermietung/",
    "Süd-Ost": "https://www.sued-ost.ch/siedlungen/freie-wohnungen",
    "BG Alpenblick": "https://www.baugenossenschaft-alpenblick.ch/freiewohnungen",
    "Eigengrund": "https://www.eigengrund.ch/objekte-mieten",
    "MBGZ": "https://www.mbgz.ch/vermietung/",
    "Hofgarten": "https://www.geho.ch/vermietung/",
    "Bahoge": "https://bahoge.ch/vermietung/",
    "Graphis": "https://www.graphis.ch/wohnungssuche/",
    "Mehr als wohnen": "https://www.mehralswohnen.ch/freie-objekte",
    "BG Glattal": "https://www.bg-glattal.ch/vermietung",
    "Schönheim": "https://schoenheim.ch/freie-wohnungen/",
    "Kraftwerk1": "https://kraftwerk1.ch/freie-objekte",
    "Rotach": "https://www.rotach.ch/portfolio/vermietung",
    "GBMZ": "https://gbmz.ch/vermietungspraxis",
    "ASIG": "https://www.asig-wohnen.ch/",
    "BG Denzlerstrasse": "https://bdz.ch/vermietung/",
    "BG Hagenbrünneli": "https://hagenbruenneli.ch/freie-objekte/",
    "BG Letten": "https://www.bgl-zuerich.ch/vermietungen",
    "BG Kleeweid": "https://www.kleeweid.ch/vermietung",
    "BG Waidberg": "https://bg-waidberg.ch/wohnen-und-leben/freie-wohnungen/",
    "BG Milchbuck": "https://www.milchbuck.ch/freie-wohnungen/",
    "BG Sonnengarten": "https://bg-sonnengarten.ch/freie-wohnungen",
    "BG Freiblick": "https://www.freiblick.ch/de/portrait/vermietung",
    "BSZ Schönau": "https://www.bsz-schoenau.ch/vermietung/",
    "BG Frohes Wohnen": "https://www.bgwohnen.ch/freie-wohnungen/",
    "Bonlieu": "https://www.bonlieu.ch/der-bonlieuwohnbereich.html",
    "BG Brunnenhof": "https://www.bgbrunnenhof.ch/dienstleistungen/vermietung/",
    "Zum Korn": "https://www.zumkorn.ch/freie-objekte",
    "BG Vrenelisgärtli": "https://vrenelisgaertli.ch/freie-wohnungen",
    "ABZ": "https://www.abz.ch/wohnen/mieten/",
    "FGZ": "https://fgzzh.ch/freie-objekte/",
    "Wogeno Zürich": "https://www.wogeno-zuerich.ch/genossenschaft/freie-wohnungen-und-objekte/",
    "Sunnige Hof": "https://sunnigehof.ch/siedlungen/freie-objekte/",
    "BAGESTRA": "https://www.bagestra.ch/objekte/index.php",
    "BG Oberstrass": "https://www.bgoberstrass.ch/vermietung",
    "BG Linth-Escher": "https://www.linthescher.ch/vermietung/wohnungen",
    "Vitasana": "https://www.vitasana.ch/wohnungen/",
    "GB Selbsthilfe": "https://gb-selbsthilfe.ch/siedlungen/mietobjekte/",
}
MANAGERS = {
    "Stiftung à Porta": "https://www.aporta-stiftung.ch/liegenschaften/wohnungsbewerbung",
    "Stiftung Hadlaub": "https://www.stiftunghadlaub.ch/mietangebote",
    "Stiftung Einfach Wohnen": "https://einfach-wohnen.ch/vermietung/",
    "Helvetia": "https://wohnung.helvetia.ch/de/",
    "BVK": "https://verfuegbare-immobilien.bvk.ch/de/",
    "Migros-Pensionskasse": "https://www.mpk.ch/immobilien/erstvermietung",
    "Mobimo": "https://www.mobimo.ch/de/immobilien/aktuelle-angebote",
    "Schaeppi": "https://www.schaeppi.ch/de/mieten-kaufen/erstvermietung.html",
    "H&B Real Estate": "https://www.hbre.ch/de/immobilienangebote",
    "HEV Zürich": "https://www.hev-zuerich.ch/objekte/mietobjekte",
    "Post Immobilien": "https://immobilien.post.ch/de/mieten-und-kaufen/mieten",
    "Tend": "https://www.tend.ch/de/vermarktungsobjekte/mieten",
    "Ledermann": "https://ledermann.com/angebot/?filter=mieten",
    "ImmoSky": "https://www.immosky.ch/de/kaufen-mieten/immobilie-mieten/",
    "Wincasa": "https://wincasa.ch/de-ch/mietinteressenten-innen/wohnen",
    "Privera": "https://www.privera.ch/immobilienangebote/inserate",
    "Apleona": "https://realestate-ch.apleona.com/angebot/mietangebote/",
    "Livit": "https://www.livit.ch/de/search/residential",
}
URLS = {
    **MANAGERS,
    **DIRECT,
    "Wohnschaft": "https://wohnschaft.ch/stadt/zuerich",
    "Genossenschaffen": "https://www.genossenschaffen.ch/wohnungen",
    "Stiftung PWG": "https://www.pwg.ch/liegenschaften/zu-vermieten",
    "Stadt Zürich": "https://www.stadt-zuerich.ch/de/lebenslagen/wohnen/freie-wohnungen.html",
}
# A provider URL can serve multiple listings. Keep a stable local fragment for each.
CITY = re.compile(r"\b80\d{2}\s+Z(?:ü|ue|u)rich\b(?![ -](?:Flughafen|Airport))", re.I)
ROOM = re.compile(
    r"(?<![\d.,])(\d{1,2}(?:[.,]\d)?)\s*[-– ]?\s*(?:Zimmer|Zi\.|rooms)", re.I
)
SIZE = re.compile(r"(\d+(?:[,.]\d+)?)\s*m\s*[²2]\b", re.I)
MONEY = re.compile(r"(?:CHF|Fr\.)\s*(\d{1,2}['’ .]\d{3}|\d{3,5})(?!\d)", re.I)
EMPTY = re.compile(
    "keine Objekte frei|keine Wohnungen verfügbar|alle Wohnungen vermietet|keine freien? (?:Mietobjekte|Wohnungen)|keine freien Objekte|alle? unsere Wohnungen vermietet|keine (?:Wohnungen|Mietobjekte) frei",
    re.I,
)


def text(tag):
    return (
        " ".join(tag.get_text(" ", strip=True).replace("\xad", "").split())
        if tag
        else ""
    )


def normalize(t):
    return re.sub(r"(\d+)\s*(?:½|1/2)", r"\1.5", t)


def ident(url, key):
    return url + "#wohnradar-" + sha256(key.encode()).hexdigest()[:16]


def record(n, row, url, addr, metrics, body):
    t = normalize(metrics)
    rooms = ROOM.search(t)
    if not rooms or not CITY.search(addr):
        return
    if re.search(
        r"\b(?:WG[- ]Zimmer|Einzelzimmer|Gewerbefläche|Bürofläche|vermietet|reserviert|subventioniert\w*|sublet for \d+ months)\b",
        body,
        re.I,
    ):
        return
    price = MONEY.search(t)
    area = SIZE.search(t)
    return row(
        n,
        url,
        addr,
        rooms[1],
        re.sub(r"\D", "", price[1]) if price else None,
        False,
        body,
        area[1] if area else None,
    )


def extract(n, html, row, page=None):
    soup = BeautifulSoup(html, "html.parser")
    url = page or URLS[n]
    results = {}

    def add(r):
        if r:
            results[r["Link"]] = r

    if n == "BG Zurlinden":
        cards = soup.select(
            ".sec-freie-mietobjekte figure, .mietobjekte_wrapper figure"
        )
        if not cards:
            cards = soup.select(".mietobjekte_wrapper .col-item")
        if not cards:
            if EMPTY.search(text(soup)):
                return {}, "Keine freien Wohnungen gemeldet"
            return {}, "Angebotsbereich nicht erkannt"
        housing = []
        for card in cards:
            title = text(card.select_one("h3") or card)
            if not re.search(
                "wohnung|maisonette|loft|duplex", title, re.I
            ) and re.search(
                r"parkplatz|einstellplatz|garage|verkaufsfläche|büro|gewerbe|lagerraum",
                title,
                re.I,
            ):
                continue
            if re.search(r"wohnung|maisonette|loft|duplex|zimmer", text(card), re.I):
                card["class"] = ["wohnung"]
                housing.append(str(card))
        if not housing:
            return {}, f"Browser · {len(cards)} Angebote · keine Wohnung erkannt"
        # Restrict extraction to the cards. The footer also contains a Zurich address.
        offer_count = len(cards)
        soup = BeautifulSoup("".join(housing), "html.parser")

    if n == "Wohnschaft":
        cards = soup.select("article.card")
        for card in cards:
            link = card.select_one('a[href^="/inserate/"]')
            if not link:
                continue
            addr = text(card.select_one(".card-location"))
            summary = text(card.select_one(".card-metrics"))
            body = text(card)
            r = record(n, row, urljoin(url, link["href"]), addr, summary, body)
            if r:
                provider = text(card.select_one(".badge--source"))
                if provider:
                    r["Hinweise"] += " · " + provider[:72]
                add(r)
        return results, (
            "Öffentliche Karten der Stadt Zürich"
            if cards
            else "Keine Inseratekarten erkannt"
        )
    if n == "Genossenschaffen":
        cards = soup.select(".apt-card")
        for card in cards:
            meta = text(card.select_one(".apt-card__meta"))
            if "Offline" in meta or not re.search("verfügbar|neu", meta, re.I):
                continue
            title = text(card.select_one(".apt-card__title"))
            facts = text(card.select_one(".apt-facts"))
            money = re.search(r"Miete\s+([0-9’' ]+)", facts)
            size = re.search(r"Fläche\s+(\d+(?:[.,]\d+)?)", facts)
            if not (size and money and CITY.search(title)):
                continue
            addr = title.split("·")[-1].strip()
            key = title + facts + meta[-17:]
            r = record(
                n,
                row,
                ident(url, key),
                addr,
                f"{title} CHF {money[1]} {size[1]} m²",
                title,
            )
            if r:
                r[
                    "Hinweise"
                ] += " · Übersicht, Direktlink nur mit Abo · Verfügbarkeit prüfen"
                add(r)
        return results, (
            "Öffentliche Eckdaten · Direktlinks im Abo"
            if cards
            else "Keine Inseratekarten erkannt"
        )
    if n == "Stiftung PWG":
        for card in soup.select(".liegenschaften-item.hauptobjekt"):
            head = card.select_one(".row1")
            if not head or not re.search(
                "wohnung|maisonette|loft|duplex", text(head), re.I
            ):
                continue
            addr = text(head.select_one(".adresse"))
            link = ident(
                url,
                addr + text(head.select_one(".titel")) + text(head.select_one(".area")),
            )
            add(record(n, row, link, addr, text(head), text(card)))
        return results, (
            "Wohnungen ohne Nebenobjekte"
            if soup.select_one(".liegenschaften-list-wrapper")
            else "Angebotsliste nicht erkannt"
        )
    # Accept only individual cards, not combinations of details from different blocks.
    root = soup.select_one("main") or soup.body or soup
    if n == "ABZ":
        block = soup.select_one(".block-freiemietobjekte__list")
        if block is not None and not text(block):
            return {}, "Leere Angebotsliste"

    selector = {
        "Stadt Zürich": "stzh-card-navigation, stzh-card, stzh-accordion-item, stzh-teaser, stzh-card-teaser",
        "ABZ": ".block-freiemietobjekte__list > li",
        "Wogeno Zürich": ".contentmiddle",
        "Sunnige Hof": ".entry-content > div",
        "FGZ": ".wohnung, .objekt",
    }.get(n, "")
    blocks = root.select(
        'article, tr, .listing, .apartment, .property, .mietobjekt, .wohnung, .objekt, .object, .card, [itemtype$="/Apartment"]'
        + (", " + selector if selector else "")
    )
    if not blocks:
        blocks = root.select("p,li")
    candidates = 0
    for card in blocks:
        body = text(card)
        if len(body) > 2200 or len(ROOM.findall(normalize(body))) != 1:
            continue
        if len(CITY.findall(body)) != 1 or not re.search(
            "wohnung|maisonette|duplex|loft", body, re.I
        ):
            continue
        candidates += 1
        if len(SIZE.findall(body)) != 1 or len(MONEY.findall(body)) != 1:
            continue
        addr = text(card.select_one(".adresse,.address,address"))
        if not CITY.search(addr):
            city = CITY.search(body)
            street = re.search(
                r"([\w.-]+(?:strasse|str\.|weg|platz|gasse|steig|rain|allee|quai|hof|halde|ring|berg|acker|graben) +\d+\w*),?\s*$",
                body[: city.start()],
                re.I,
            )
            addr = ((street[1] + ", ") if street else "") + city[0]
        href = ident(
            url, addr + str(ROOM.findall(normalize(body))) + str(SIZE.findall(body))
        )
        links = card.select("a[href],stzh-cta[href]")
        if card.has_attr("href"):
            links.insert(0, card)
        for a in links:
            target = urlsplit(urljoin(url, a["href"]))
            if (
                target.scheme == "https"
                and target.netloc == urlsplit(url).netloc
                and target.path != urlsplit(url).path
                and not target.query
                and re.search(
                    "miet|wohn|objekt|inserat|publication|expos", target.path, re.I
                )
            ):
                href = target._replace(fragment="").geturl()
                break
        add(record(n, row, href, addr, body, body))
    if n == "BG Zurlinden":
        return results, f"Browser · {offer_count} Angebote · " + (
            "Öffentliche Inserate" if results else "Wohnungsdetails direkt prüfen"
        )
    if results:
        return results, "Öffentliche Inserate"
    if candidates:
        return {}, "Inserat unvollständig · direkt prüfen"
    body = text(root)
    if EMPTY.search(body) or "keine Wohnungen frei" in body:
        return {}, "Keine freien Wohnungen gemeldet"
    if n == "Kraftwerk1" and "Mitgliedern" in body:
        return {}, "Wohnungen via Mitgliedernewsletter"
    if n == "GBMZ" and "keine Anmeldung möglich" in body:
        return {}, "Anmeldung geschlossen"
    if n == "Hofgarten" and "Warteliste" in body:
        return {}, "Digitale Warteliste · keine Inserate erkannt"
    if n in ("MBGZ", "BG Glattal") and "flatfox" in html.lower():
        return {}, "Vermietung über Flatfox"
    if "homegate.ch" in html.lower():
        return {}, "Verweis auf Homegate · keine direkten Treffer"
    if "javascript" in text(root).lower():
        return {}, "JavaScript erforderlich"
    return {}, "Keine auswertbare Zürcher Wohnung erkannt"
