"""Parsers for publicly visible Swiss rental results. Detail checks for Rentumo run separately in scan.py."""

import json, re
from urllib.parse import urljoin, urlsplit
from portals import CITY, STREET
from coops import normalize

URLS = {
    "Tauschwohnung": "https://www.tauschwohnung.com/zuerich",
    "Ron Orp": "https://ronorp.net/zurich/market/housing",
    "Tutti": "https://www.tutti.ch/de/q/immobilien-zuerich-wohnungen-mieten/Ak8CqcmVhbEVzdGF0ZZSSkqtsaXN0aW5nVHlwZalhcGFydG1lbnSSqXByaWNlVHlwZaRSRU5UwMCRk6hsb2NhdGlvbq9nZW8tY2l0eS16dXJpY2jA",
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


URLS["Anibis"] = URLS["Tutti"].replace("www.tutti.ch", "www.anibis.ch")


def page_urls(n, full):
    u = URLS[n]
    count = {
        "Tauschwohnung": 60,
        "Tutti": 12,
        "Anibis": 12,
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


def market_cards(name, soup, row):
    """Use offer facts only. A swap card's footer describes the wanted flat."""
    base = URLS[name]
    if name == "Tauschwohnung":
        for card in soup.select("article.tw-ui-offer-list-item-card"):
            link = card.select_one('a[href^="/expose/"]')
            district = field(
                (
                    txt(card.select_one(".tw-ui-offer-list-item-card-body .location"))
                    if card.select_one(".tw-ui-offer-list-item-card-body .location")
                    else ""
                ),
                r"^Zürich, Kreis (1[0-2]|[1-9])\b",
            )
            if (
                not link
                or not district
                or not re.fullmatch(r"/expose/\d+", link["href"])
            ):
                continue
            facts = " ".join(
                txt(x) for x in card.select(".tw-ui-housing-core-value-item")
            )
            rooms = field(facts, r"(\d+(?:[.,]5)?)\s*Zi")
            size = field(facts, r"(\d+(?:[.,]\d+)?)\s*m²")
            price = amount(facts)
            if not rooms or not size or not price:
                continue
            result = row(
                name,
                urljoin(base, link["href"]),
                "Zürich, Kreis " + district,
                rooms,
                price,
                False,
                "Tauschwohnung " + txt(link),
                size,
            )
            if not result:
                continue
            result["kreis"] = int(district)
            result["netRent"] = int(price)
            result["Hinweise"] = "Nettomiete · Nebenkosten prüfen"
            footer = card.select_one(".tw-ui-offer-list-item-card-footer-search")
            if footer:
                wanted = []
                place = footer.select_one(".location")
                if place and re.fullmatch(
                    r"in [A-Za-zÀ-ÿ .-]{2,36}(?: \+\d+)?", txt(place)
                ):
                    wanted.append(txt(place)[3:])
                for pat, fmt in [
                    (r"ab (\d+(?:[.,]5)?) Zimmer", "ab {} Zi."),
                    (r"ab (\d+) m²", "ab {} m²"),
                    (r"bis CHF ([\d'’]+)", "bis CHF {}"),
                ]:
                    value = field(txt(footer), pat)
                    if value:
                        wanted.append(fmt.format(value))
                if wanted:
                    result["swapWanted"] = wanted
            yield result
    elif name == "Tutti":
        for link in soup.select('a[href^="/de/vi/"]'):
            if not re.fullmatch(r"/de/vi/\d+", link["href"]):
                continue
            card = link.parent.parent
            if len({a["href"] for a in card.select('a[href^="/de/vi/"]')}) != 1:
                continue
            t = txt(card)
            zip_code = field(t, r"\bZürich,\s*(80\d\d)\b")
            rent = field(t, r"(\d{1,2}['’ ]?\d{3})\.\-\s*pro Monat")
            if zip_code and rent:
                yield classified(
                    row, name, urljoin(base, link["href"]), zip_code, t, rent
                )
    elif name == "Ron Orp":
        for card in soup.select(".infinite-scroll-component > div"):
            t = txt(card)
            link = card.select_one('a[href*="/market/posts/"]')
            offer = re.search(
                r"\b(Biete|Tauschen|Tausche) CHF (\d{1,2}['’ ]?\d{3})\b", t
            )
            city = CITY.search(t)
            if not link or not offer or not city:
                continue
            url = urlsplit(urljoin(base, link["href"]))
            if url.netloc != "ronorp.net" or not re.fullmatch(
                r"/market/posts/[\w-]+", url.path
            ):
                continue
            result = classified(
                row,
                name,
                urljoin(base, url.path),
                city[1],
                t[: offer.start()],
                offer[2],
            )
            if result and offer[1] != "Biete":
                result["swap"] = True
            yield result


def classified(row, name, url, zipcode, body, rent):
    if re.search(
        r"\b(?:suche[n]? (?:eine |ab |wohnung)|wohnungsgesuch|wohnungssuche|nachmieter gesucht für ein zimmer|wg[- ]zimmer|mitbewohner|subventioniert\w*|zu verkaufen)\b",
        body,
        re.I,
    ):
        return
    rooms = re.findall(
        r"(?<![\d.,])(\d+(?:[.,]5)?)\s*[- ]?(?:zimmer|zi\b|rooms)", body, re.I
    )
    areas = re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*m[²2]", body, re.I)
    if not rooms or not areas:
        return
    return row(
        name,
        url,
        zipcode + " Zürich",
        rooms[0],
        re.sub(r"\D", "", rent),
        False,
        body,
        areas[0],
    )


def parse(n, s, row):
    if n in ("Tutti", "Ron Orp", "Tauschwohnung"):
        yield from market_cards(n, s, row)
        return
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


def tutti_candidates(soup, limit, name="Tutti"):
    # Detail pages expose structured room counts and floor area missing in teasers.
    result = {}
    for link in soup.select('a[href^="/de/vi/"]'):
        if not re.fullmatch(r"/de/vi/\d+", link["href"]):
            continue
        card = link.parent.parent
        if len({a["href"] for a in card.select('a[href^="/de/vi/"]')}) != 1:
            continue
        t = txt(card)
        code = field(t, r"\bZürich,\s*(80\d\d)\b")
        rent = field(t, r"(\d{1,2}['’ ]?\d{3})\.\-\s*pro Monat")
        rooms = field(t, ROOM)
        if rooms and float(rooms.replace(",", ".")) < 5:
            continue
        if code and rent and int(re.sub(r"\D", "", rent)) <= limit:
            result[urljoin(URLS[name], link["href"])] = bool(rooms)
    return result


def tutti_detail(url, soup, row, name="Tutti"):
    data = txt(soup)
    match = re.search(
        r"Preis CHF ([\d'’]+)\.- pro Monat PLZ (80\d\d) Zimmer (\d+(?:[.,]\d+)?) Fläche (\d+(?:[.,]\d+)?)\b",
        data,
    )
    if not match or not re.search(r"\b" + match[2] + r",? Zürich\b", data):
        return
    node = soup.select_one('script[type="application/ld+json"]')
    product = json.loads(node.string) if node else {}
    body = txt(soup.select_one("h1")) + " " + str(product.get("description", ""))
    if re.search(
        r"\b(?:wohnungsgesuch|wohnungssuche|wg[- ]zimmer|mitbewohner|subventioniert\w*|einfamilienhaus)\b",
        body,
        re.I,
    ):
        return
    return row(
        name,
        url,
        match[2] + " Zürich",
        match[3],
        re.sub(r"\D", "", match[1]),
        False,
        body,
        match[4],
    )


def swap_detail(record, soup, fixed_term, possible_term):
    import listing_info

    body = next(
        (txt(h.parent) for h in soup.select("article h2") if txt(h) == "Beschreibung"),
        "",
    )
    costs = next(
        (txt(h.parent) for h in soup.select("article h2") if txt(h) == "Kosten"), ""
    )
    rent = field(costs, r"Kaltmiete CHF ([\d'’]+)")
    fee = field(costs, r"Nebenkosten CHF ([\d'’]+)")
    if not body or not rent or not fee:
        return False
    net = int(re.sub(r"\D", "", rent))
    if net != record["netRent"]:
        return False
    record["CHF"] = net + int(re.sub(r"\D", "", fee))
    record["Hinweise"] = "Befristet" if fixed_term(body) else ""
    record["leaseHint"] = possible_term(body)
    record.update(listing_info.details(body))
    return True
