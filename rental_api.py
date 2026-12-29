"""Optional server-side rental searches. Follow provider pagination with a per-portal quota."""

import os
import re
import requests
import listing_info

ENDPOINTS = {
    "Homegate": ("SCRAPPA_API_KEY", "https://scrappa.co/api/homegate/search"),
    "ImmoScout24": ("SCRAPPA_API_KEY", "https://scrappa.co/api/immoscout24-ch/search"),
    "Comparis": ("APISH_KEY", "https://api.api.sh/comparis/v1/search"),
}


def params(name, limit):
    if name == "Comparis":
        return dict(
            location="Zürich",
            deal="rent",
            property_type="apartment",
            rooms_min=5,
            area_min=120,
            price_max=limit,
            sort="newest",
            language="de",
            page=1,
        )
    args = dict(
        offer_type="rent", min_rooms=5, min_area=120, max_price=limit, page=1, size=50
    )
    if name == "Homegate":
        return dict(args, location="city-zurich", sort="newest")
    return dict(
        args,
        geo_tags="geo-city-zurich",
        property_type="apartment",
        language="de",
        sort_by="date",
        sort_direction="desc",
    )


def pick(obj, *fields):
    if isinstance(obj, dict):
        for k in fields:
            if obj.get(k) is not None:
                return obj[k]


def number(v):
    if isinstance(v, bool):
        return None
    t = str(v).replace("’", "").replace("'", "").replace(",", ".").strip()
    if not re.fullmatch(r"\d{1,7}(?:\.\d+)?", t):
        return None
    return float(t)


def address(x):
    a = x.get("address") or x
    if isinstance(a, str):
        m = re.fullmatch(
            r"(?:(.{1,82}?)\s*,?\s+)?(80\d\d)\s+Z(?:ü|ue|u)rich(?:,? (?:ZH|Schweiz|Switzerland))?",
            a.strip(),
            re.I,
        )
        if not m:
            return
        street, code = m.groups()
    else:
        city = pick(a, "locality", "city", "town", "municipality")
        code = str(
            pick(
                a, "postal_code", "postcode", "zip_code", "zip", "postalCode", "zipCode"
            )
        )
        if not re.fullmatch(r"Z(?:ü|ue|u)rich", str(city), re.I) or not re.fullmatch(
            "80[0-9]{2}", code
        ):
            return
        street = pick(a, "street", "street_address", "streetAddress")
        house = pick(a, "house_number", "street_number", "houseNumber")
        if street and house and not str(street).endswith(str(house)):
            street = f"{street} {house}"
    return (
        (street.rstrip(",") + ", " if isinstance(street, str) and street else "")
        + code
        + " Zürich"
    )


def listing(name, x, row):
    if not isinstance(x, dict) or x.get("offer_type", x.get("deal", "rent")) != "rent":
        return
    addr = address(x)
    if not addr:
        return
    ident = str(pick(x, "id", "listing_id", "property_id"))
    if not re.fullmatch(r"[0-9]{1,18}", ident):
        return
    # Construct only known public listing links. Never forward provider query strings.
    link = {
        "Homegate": "https://www.homegate.ch/mieten/",
        "ImmoScout24": "https://www.immoscout24.ch/mieten/",
        "Comparis": "https://www.comparis.ch/immobilien/marktplatz/details/show/",
    }[name] + ident
    body = " ".join(
        str(x.get(k) or "")
        for k in (
            "title",
            "description",
            "summary",
            "description_text",
            "key_facts",
            "subtitle",
            "property_type",
            "categories",
        )
    )
    if re.search(
        r"\b(?:einfamilienhaus|reihenhaus|doppelhaushälfte|familienhaus|villa|house|maison individuelle|wg[- ]zimmer|gewerberaum|bürofläche)\b",
        str(x.get("title", ""))
        + " "
        + str(x.get("property_type", ""))
        + " "
        + str(x.get("categories", "")),
        re.I,
    ):
        return
    if any(
        str(x.get(k)).lower() in ("true", "1", "yes")
        for k in ("is_temporary", "fixed_term", "is_fixed_term", "isTemporary")
    ) or any(
        listing_info.day(x.get(k))
        for k in ("available_until", "availableUntil", "lease_end", "rental_end_date")
    ):
        body += " befristet"
    p = x.get("price")
    if (pick(p, "currency") or x.get("currency") or "CHF") != "CHF":
        return
    if str(pick(p, "interval") or "MONTH").upper() not in ("MONTH", "MONTHLY"):
        return
    gross = number(pick(p, "gross", "gross_rent") or x.get("gross_rent"))
    price = gross or number(
        pick(p, "amount", "value", "number") if isinstance(p, dict) else p
    )
    area = number(
        pick(x, "living_space", "area", "living_area", "area_m2", "living_space_m2")
    )
    rooms = number(pick(x, "rooms", "number_of_rooms", "room_count"))
    if name == "Comparis":
        facts = pick(x, "key_facts", "facts", "keyFacts")
        rooms = rooms or number(pick(facts, "rooms", "number_of_rooms"))
        if not rooms:
            m = re.search(
                r"(?<![\d.,])(\d{1,2}(?:[.,]\d)?)\s*[- ]?\s*(?:Zimmer|Zi\.|rooms)",
                str(facts) + " " + str(x.get("title", "")),
                re.I,
            )
            if m:
                rooms = number(m[1])
    if not all((price, rooms, area)):
        return
    result = listing_info.enrich(
        row(name, link, addr, rooms, price, bool(gross), body, area), x
    )

    net = number(pick(p, "net", "net_rent") or x.get("net_rent"))
    if result and gross and net and 0 < net < gross:
        result["netRent"] = net
    return result


def decode(name, payload, row):
    if (
        not isinstance(payload, dict)
        or payload.get("success") is False
        or payload.get("error")
    ):
        raise ValueError
    data = payload.get("data", payload)
    entries = (
        data
        if isinstance(data, list)
        else pick(data, "results", "listings", "properties", "items", "offers")
    )
    if not isinstance(entries, list):
        raise ValueError
    rows = {}
    for x in entries:
        r = listing(name, x, row)
        if r:
            rows[r["Link"]] = r
    more = (
        pick(pick(data, "pagination"), "has_more")
        or pick(data, "next_page")
        or payload.get("next_page")
    )
    note = "Seite 1" + (" · weitere Seiten vorhanden" if more else "")
    if entries and not rows:
        note += " · keine auswertbaren Inserate"
    return rows, note


def next_page(payload, current):
    data = payload.get("data", payload)
    for part in (pick(data, "pagination"), payload.get("pagination"), data, payload):
        if not isinstance(part, dict):
            continue
        for field in ("next_page", "nextPage"):
            if field in part:
                value = part[field]
                if value in (None, False, "", "0"):
                    return None
                # Never request a provider-supplied URL with an API key.
                if isinstance(value, str) and value.startswith("https://"):
                    from urllib.parse import parse_qs, urlsplit

                    value = parse_qs(urlsplit(value).query).get("page", [""])[0]
                if not str(value).isdigit():
                    raise ValueError
                return int(value)
        more = pick(part, "has_more", "hasMore", "hasNextPage", "has_next_page")
        if more is not None:
            return current + 1 if str(more).lower() in {"1", "true"} else None
        total = pick(part, "total_pages", "totalPages", "last_page")
        if total is not None:
            return current + 1 if current < int(total) else None
    return None


def collect(name, row, limit, fallback):
    if name not in ENDPOINTS:
        return fallback(name)
    secret, url = ENDPOINTS[name]
    key = os.getenv(secret, "").strip()
    provider = "API.SH" if name == "Comparis" else "Scrappa"
    issue = (
        "nur im Zeitplan"
        if os.getenv("GITHUB_ACTIONS")
        and (
            os.getenv("GITHUB_EVENT_NAME") != "schedule"
            or os.getenv("GITHUB_RUN_ATTEMPT") != "1"
        )
        else "kein Schlüssel"
    )
    if key:
        rows = {}
        seen = set()
        page = 1
        budget = max(1, int(os.getenv("API_MAX_PAGES", "10")))
        for _ in range(budget):
            if page in seen:
                issue = "wiederholte Seite"
                break
            try:
                resp = requests.get(
                    url,
                    params=dict(params(name, limit), page=page),
                    headers={"x-api-key": key},
                    timeout=(6, 60),
                    allow_redirects=False,
                )
                if resp.status_code != 200:
                    issue = f"HTTP {resp.status_code}"
                    break
                payload = resp.json()
                batch, note = decode(name, payload, row)
                if batch and not batch.keys() - rows.keys():
                    issue = "wiederholte Ergebnisse"
                    break
                seen.add(page)
                for link, item in batch.items():
                    if link not in rows or "Befristet" in item["Hinweise"]:
                        rows[link] = item
                page = next_page(payload, page)
                if page is None:
                    if not rows and "keine auswertbaren" in note:
                        issue = "keine auswertbaren Inserate"
                        break
                    return (
                        name,
                        rows,
                        f"{provider} · {len(seen)} Seiten geprüft",
                        len(seen),
                    )
            except requests.RequestException:
                issue = "Abruf fehlgeschlagen"
                break
            except (ValueError, TypeError, AttributeError, KeyError):
                issue = "Antwortformat prüfen"
                break
        else:
            issue = "Seitenlimit erreicht"
        if rows or len(seen) > 1:
            return (
                name,
                rows,
                f"{provider} · {len(seen)} Seiten · weitere Seiten offen ({issue})",
                len(seen),
            )
    _, rows, status, count = fallback(name)
    if status.startswith("Unvollständig"):
        code = re.search(r"HTTP \d{3}|robots.txt", status)
        status = code[0] if code else "Abruf fehlgeschlagen"
    return name, rows, f"{provider} · {issue} · Webseite: {status}", count
