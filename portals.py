"""Read listing cards and local HTML exports. No browser session required."""

from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import re
from bs4 import BeautifulSoup

PATHS = {
    "Homegate": r"/(?:de/)?(?:mieten|rent)/\d+",
    "ImmoScout24": r"/(?:de/)?(?:mieten|rent)/\d+",
    "Comparis": r"/immobilien/marktplatz/details/show/\d+",
    "Immobilier": r"/de/mieten/.+-\d{5,}",
    "Newhome": r"/de/mieten/.+/detail/\d+",
    "RealAdvisor": r"/de/(?:mieten|immobilien|wohnung-mieten|listing|objekt)/.+",
}
ROOM = re.compile(
    r"(?<![\d.,])(\d{1,2}(?:[.,]5)?)\s*[-– ]?\s*(?:Zimmer|rooms|Zi\.|pièces)", re.I
)
MONEY = re.compile(r"(?:CHF|Fr\.)\s*([1-9]\d?[’'., ]\d{3}|\d{3,5})(?!\d)", re.I)
AREA = re.compile(r"(\d+(?:[.,]\d+)?)\s*m\s*[²2]", re.I)
CITY = re.compile(r"\b(80\d{2})\s+Z(?:ü|ue|u)rich\b(?![- ](?:Flughafen|Airport))", re.I)
STREET = r"[\w.-]+(?:strasse|straße|str\.|weg|platz|gasse|steig|rain|allee|quai|hof|halde|ring|berg|acker|graben) +\d+[a-zA-Z]?"


def cards(n, url, soup, row):
    host = urlsplit(url).hostname.removeprefix("www.")
    found = {}
    for a in soup.select("a[href]"):
        u = urlsplit(urljoin(url, a["href"]))
        if u.scheme != "https" or (u.hostname or "").removeprefix("www.") != host:
            continue
        path = u.path.rstrip("/")
        if not re.fullmatch(PATHS[n], path) or re.search(r"[<>\s|]", path):
            continue
        link = "https://" + urlsplit(url).netloc + path
        node = a
        for depth in range(5):
            if not node or node.name in ("body", "html", "[document]"):
                break
            if (
                depth
                and len(
                    {
                        x["href"].split("?")[0]
                        for x in node.select("a[href]")
                        if re.fullmatch(PATHS[n], urlsplit(x["href"]).path.rstrip("/"))
                    }
                )
                > 1
            ):
                break
            t = " ".join(node.get_text(" ", strip=True).split())
            t = re.sub(r"(\d+)\s*(?:½|1/2)", r"\1.5", t)
            t = t.replace("m²80", "m² 80")
            if n == "Newhome":
                t = re.sub(r"CHF\s*/\s*Monat\s*:?", "CHF ", t, flags=re.I)
            room = ROOM.search(t)
            city = CITY.search(t)
            if room and city:
                # Newhome sometimes puts price and area outside the title link.
                if (
                    n == "Newhome"
                    and depth == 0
                    and (not MONEY.search(t) or not AREA.search(t))
                ):
                    parent = node.parent
                    if (
                        parent
                        and parent.name not in ("body", "html", "[document]")
                        and len(parent.select('a[href*="/detail/"]')) == 1
                    ):
                        node = parent
                        continue
                before = re.search("(" + STREET + r"),?\s*$", t[: city.start()], re.I)
                after = re.match(r"\s*,?\s*(" + STREET + r")\b", t[city.end() :], re.I)
                street = before or after
                address = ((street[1] + ", ") if street else "") + city[0]
                money = MONEY.search(t)
                area = AREA.search(t)
                rent = re.sub(r"\D", "", money[1]) if money else None
                record = row(
                    n,
                    link,
                    address,
                    room[1],
                    rent,
                    False,
                    t,
                    area[1].replace(",", ".") if area else None,
                )
                if record:
                    values = {m.replace(",", ".") for m in ROOM.findall(t)}
                    if len(values) > 1 and "5.5" in values:
                        record["Hinweise"] += " · widersprüchliche Zimmerzahl"
                    if link not in found or (rent and not found[link]["CHF"]):
                        found[link] = record
                break
            node = node.parent
    yield from found.values()


def imports(n, url, row, root=Path("import")):
    folder = root / n
    rows = {}
    errors = 0
    files = 0
    for file in sorted(folder.glob("*")):
        if file.suffix.lower() not in (".html", ".htm", ".eml"):
            continue
        files += 1
        try:
            if file.stat().st_size > 15000000:
                raise ValueError("Datei zu gross")
            data = file.read_bytes()
            if file.suffix.lower() == ".eml":
                message = BytesParser(policy=policy.default).parsebytes(data)
                part = message.get_body(preferencelist=("html",))
                if not part:
                    raise ValueError("kein HTML")
                data = part.get_content()
            for r in cards(n, url, BeautifulSoup(data, "html.parser"), row):
                r["Hinweise"] += " · Import, Aktualität prüfen"
                rows[r["Link"]] = r
        except (ValueError, LookupError, TypeError, AttributeError, OSError):
            errors += 1
    return rows, files, errors
