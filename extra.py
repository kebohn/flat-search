"""Parsers for publicly visible Swiss rental results. Detail checks for Rentumo run separately in scan.py."""

import json, re
from urllib.parse import urljoin, urlsplit
from portals import CITY, STREET
from coops import normalize

URLS = {
    "ImmoStreet": "https://www.immostreet.ch/de/mieten/wohnung/in-zuerich/zimmer-5.0-",
    "Lookmove": "https://www.lookmove.ch/de/immobilien/mieten/wohnung%2C1/zurich%2C203968",
    "UrbanHome": "https://www.urbanhome.ch/suchen/mieten/wohnen/zh/zuerich",
    "iCasa": "https://icasa.ch/mietangebote?geoid=ch-zurich-zurich-zurich",
    "Rentumo": "https://rentumo.ch/miete-wohnung/zuerich-kanton-zuerich/5-zimmer",
    "Rentola": "https://rentola.ch/mieten/wohnung/5-schlafzimmer/zurich",
    "ImmoMailing": "https://immomailing.ch/public/",
    "Walde": "https://www.walde.ch/listing?objecttype=apartments&page=1&type=rent",
    "Regimo Zürich": "https://regimo-zuerich.ch/mieten/kaufen",
}


def page_urls(n, full):
    u = URLS[n]
    count = {
        "ImmoStreet": 3,
        "Lookmove": 7,
        "UrbanHome": 6,
        "iCasa": 5,
        "Rentumo": 3,
        "Rentola": 3,
    }.get(n, 1)
    if not full and n != "ImmoStreet":
        count = 1
    urls = [u]
    for page in range(2, count + 1):
        if n == "Rentumo":
            url = f"https://rentumo.ch/mietobjekte?bedrooms=5&location=zuerich-kanton-zuerich&page={page}&types=apartment"
        elif n == "iCasa":
            url = f"https://icasa.ch/mietangebote?page={page}&sort=&geoid=ch-zurich-zurich-zurich"
        else:
            url = (
                u
                + "?"
                + {"ImmoStreet": "pageNum", "Lookmove": "pageNumber"}.get(n, "page")
                + "="
                + str(page)
            )
        urls.append(url)
    return urls


def txt(a, sel=None):
    x = a.select_one(sel) if sel else a
    return normalize(" ".join(x.get_text(" ", strip=True).split())) if x else ""


def field(t, pat):
    m = re.search(pat, t, re.I)
    return m[1] if m else None


def amount(t):
    m = field(t, r"(?<!\d)(\d{1,2}['’., ]\d{3}|\d{3,5})(?!\d)")
    return re.sub(r"\D", "", m) if m else None


ROOM = r"(?<![\d.,])(\d{1,2}(?:[.,]\d)?)\s*[- ]?\s*(?:Zimmer|Räume|Raum|Zi\.)"
AREA = r"(\d+(?:[.,]\d+)?)\s*m\s*[²2]"


def parse(n, s, row):
    base = URLS[n]

    def emit(href, addr, rooms, area, price, body="", gross=False):
        if not href or not addr or not rooms:
            return
        if not CITY.search(addr) and not (n == "Rentumo" and addr.endswith("Zürich")):
            return
        addr = re.sub(r"(?<=[^,\s])\s+(?=80\d\d\s+Z)", ", ", addr)
        link = urlsplit(urljoin(base, href))
        if (
            link.scheme != "https"
            or link.netloc != urlsplit(base).netloc
            and not (
                n == "ImmoStreet"
                and link.netloc in ["www.homegate.ch", "www.immoscout24.ch"]
            )
        ):
            return
        if not link.path.strip("/") or re.search(r"[<>\s]", link.path):
            return
        if re.search(
            r"\b(?:wg[- ]zimmer|mitbewohner|sublet for \d+ months)\b",
            body,
            re.I,
        ):
            return
        try:
            record = row(
                n,
                link._replace(query="", fragment="").geturl(),
                addr,
                rooms,
                price,
                gross,
                body,
                area,
            )
        except (ValueError, TypeError):
            return
        if record and n in ("Rentola", "Rentumo"):
            record["Hinweise"] += " · Anbieterangaben prüfen, evtl. Abo"
        return record

    if n == "ImmoStreet":
        for a in s.select("article.results-item"):
            link = a.select_one("a.link[href]")
            if not link:
                continue
            fields = {
                txt(i, ".key"): txt(i, ".value")
                for i in a.select("li.item")
                if i.select_one(".key")
            }
            record = emit(
                link["href"],
                txt(a, ".location"),
                fields.get("Zimmer"),
                field(fields.get("Wohnfläche", ""), AREA),
                amount(txt(a, ".price .amount")),
                txt(a),
            )
            if record:
                record["_images"] = [img["src"] for img in a.select("img[src]")[:2]]
                yield record
    elif n == "Lookmove":
        for a in s.select('a[href^="/de/angebot/mieten/"]'):
            t = txt(a)
            city = CITY.search(t)
            if not city:
                continue
            street = field(
                t[city.end() :],
                r"^\s*-\s*(.{1,76}?)\s+(?:Wohnung|Maisonette|Attika|Duplex|Loft)\b",
            )
            addr = (street + ", " if street else "") + city[0]
            yield emit(
                a["href"],
                addr,
                field(t, ROOM),
                field(t, AREA),
                amount(t.split("CHF", 1)[-1]) if "CHF" in t else None,
                t,
            )
    elif n == "UrbanHome":
        for a in s.select("a[data-details-url][href]"):
            if "Wohnung" not in txt(a, ".kind"):
                continue
            facts = txt(a, ".facts")
            img = a.select_one("img[alt]")
            yield emit(
                a["href"],
                txt(a, ".addr"),
                field(facts, ROOM),
                field(facts, AREA),
                amount(txt(a, ".price")),
                txt(a) + " " + (img["alt"] if img else ""),
            )
    elif n == "iCasa":
        for a in s.select(".archive-properties__item"):
            link = a.select_one("a.propertycard__header[href]")
            if (
                not link
                or "Wohnen" not in txt(a)
                or not re.search(
                    r"wohnung|maisonette|duplex|loft",
                    txt(a, ".propertycard__category"),
                    re.I,
                )
            ):
                continue
            addr = " ".join(
                txt(a, f'[itemprop="{k}"]')
                for k in ["streetAddress", "postalCode", "addressLocality"]
            ).strip()
            price = txt(a, ".propertycard__price")
            if not re.search(r"/\s*Monat", price) or re.search(AREA, price):
                continue
            yield emit(
                link["href"],
                addr,
                field(txt(a), r"Zimmer\s+(\d+(?:[.,]\d+)?)"),
                field(txt(a), r"Wohnfläche\s*" + AREA),
                amount(price),
                txt(a) + " " + link["href"],
            )
    elif n == "Rentumo":
        for a in s.select('a[href^="/inserate/"]'):
            if txt(a, "p") != "Zürich":
                continue
            t = txt(a)
            m = re.search(
                r"(\d+(?:[.,]\d+)?) Zimmer Wohnung (\d+(?:[.,]\d+)?) m² CHF ([0-9.\'’]+)",
                t,
            )
            if not m:
                continue
            street = field(t, "(" + STREET + r")\b")
            yield emit(
                a["href"],
                (street + ", " if street else "") + "Zürich",
                m[1],
                m[2],
                amount(m[3]),
                t + " " + a["href"].replace("-", " "),
            )
    elif n == "Rentola":
        for p in s.select("p"):
            t = txt(p)
            if "Zimmer Wohnung von" not in t:
                continue
            card = p.parent.parent
            link = card.select_one('a[href^="/listings/"]')
            if not link:
                continue
            fields = [txt(x) for x in card.select("p")]
            if len(fields) != 3 or "CHF" not in fields[2]:
                continue
            # Only use a room count independently corroborated by the title.
            rooms = field(t, ROOM)
            title = field(link["href"], r"(?<!\d)(\d(?:-5)?)-(?:room|zimmer|zi)[s-]")
            if not title or not rooms or float(title.replace("-", ".")) != float(rooms):
                continue
            yield emit(
                link["href"],
                fields[1].split(", Switzerland")[0],
                rooms,
                field(t, AREA),
                amount(fields[2]),
                txt(card) + " " + link["href"].replace("-", " "),
            )
    elif n == "ImmoMailing":
        for a in s.select('a[href*="/inserate/"]'):
            if not re.search("wohnung|maisonette|loft", txt(a, "h4"), re.I):
                continue
            rent = txt(a, ".immoad-item-miete")
            yield emit(
                a["href"],
                txt(a, ".immoad-item-address"),
                field(txt(a, ".immoad-item-zimmer"), r"Zimmer\s*(\d+(?:[.,]\d+)?)"),
                field(txt(a, ".immoad-item-flaeche"), r"Fläche\s*(\d+(?:[.,]\d+)?)"),
                amount(rent),
                txt(a),
                "inkl. NK" in rent,
            )
    elif n == "Regimo Zürich":
        for a in s.select('a[href*="mietinteressentendetail/"]'):
            cells = [txt(i) for i in a.select(".card-text-inner")]
            if len(cells) == 5 and cells[1] == "Wohnung" and "CHF/Monat" in cells[4]:
                yield emit(
                    a["href"],
                    cells[0],
                    cells[3],
                    field(cells[2], AREA),
                    amount(cells[4]),
                    txt(a),
                )
    elif n == "Walde":
        for script in s.select("script"):
            m = re.search(r"\ballProperties\s*:\s*(?=\[)", script.string or "")
            if not m:
                continue
            entries, _ = json.JSONDecoder().raw_decode(script.string[m.end() :])
            for x in entries:
                if (
                    x.get("listingType") != "Vermietung"
                    or x.get("listingStatus") != "Aktiv"
                    or x.get("propertyTypeText") != "Wohnung"
                    or x.get("city") != "Zürich"
                ):
                    continue
                addr = f"{x.get('address') or ''} {x.get('postalCode')} Zürich".strip()
                yield emit(
                    x.get("link"),
                    addr,
                    x.get("numberOfRooms"),
                    x.get("livingSpaceM2"),
                    x.get("price"),
                    str(x.get("title")) + " " + str(x.get("text")),
                )
