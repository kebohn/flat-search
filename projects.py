"""Zürich development leads. Never promote a project to a verified rental."""

import calendar
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
from protego import Protego
from listing_info import POLYGONS, MONTHS

URLS = {
    "letzi": "https://letzigarten.ch/",
    "alt": "https://www.altwiesen-schwamendingen.ch/projekt/gebaeude",
    "fgz": "https://fgzzh.ch/vermietung-grossalbis/",
    "abz": "https://www.abz-koch.ch/vermietung/ablauf/",
    "birch": "https://www.birch-seebach.ch/wohnen/projekt",
    "erst1": "https://www.erstbezug.ch/immobilie/haus/mieten/zuerich/neubau-neubau-mietwohnungen-in-zuerich-schwamendingen/",
    "erst3": "https://www.erstbezug.ch/immobilie/haus/mieten/zuerich/neubau-neubau-mietwohnungen-in-zuerich-affoltern/",
    "wohn": "https://www.wohnmaulwurf.ch/neubauprojekte",
}
NAMES = dict(
    letzi="Letzigarten",
    alt="Altwiesen",
    fgz="FGZ Grossalbis",
    abz="ABZ Koch",
    birch="Birch Seebach",
    erst1="Erstbezug · Schwamendingen",
    erst3="Erstbezug · Affoltern",
    wohn="Wohnmaulwurf · Neubauprojekte",
)
AGENT = "WohnRadar/1.0"
REGIONS = {name: k for k, name, _ in POLYGONS}
REGIONS.update({"Schwamendingen": 12, "Leutschenbach": 11})
SEASONS = {
    "anfang": (1, 3),
    "frühling": (3, 5),
    "frühjahr": (3, 5),
    "sommer": (6, 8),
    "herbst": (9, 11),
    "ende": (10, 12),
    "winter": (12, 12),
    **{f"q{i}": (3 * i - 2, 3 * i) for i in range(1, 5)},
}
WHEN = r"(?:(?:" + "|".join([*MONTHS, *SEASONS]) + r")\s+)?20\d{2}"


def window(label, today):
    """Overlap with next two calendar years. Do not invent precise move dates."""
    parts = label.lower().split()
    year = int(parts[-1])
    unit = parts[0]
    if unit in MONTHS:
        lo = hi = 1 + MONTHS.index(unit)
    else:
        lo, hi = SEASONS.get(unit, (1, 12))
    start = date(year, lo, 1)
    end = date(year, hi, calendar.monthrange(year, hi)[1])
    limit = date(
        today.year + 2,
        today.month,
        min(today.day, calendar.monthrange(today.year + 2, today.month)[1]),
    )
    if end < today or start > limit:
        return
    return start.isoformat(), end.isoformat()


def midpoint(area):
    # Use a point inside the named neighbourhood, never present it as a house.
    if area == "Schwamendingen":
        area = "Schwamendingen-Mitte"
    for _, name, ring in POLYGONS:
        if name != area:
            continue
        y = (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2
        xs = sorted(
            a + (y - b) * (c - a) / (d - b)
            for (a, b), (c, d) in zip(ring, ring[1:])
            if (b > y) != (d > y)
        )
        if len(xs) >= 2:
            left, right = max(
                zip(xs[::2], xs[1::2]), key=lambda pair: pair[1] - pair[0]
            )
            return dict(kind="district", lat=y / 1e6, lon=(left + right) / 2e6)


def clean(node):
    return (
        " ".join(node.get_text(" ", strip=True).replace("\xad", "").split())
        if node
        else ""
    )


def parse(key, html, today):
    soup = BeautifulSoup(html, "html.parser")
    body = clean(soup)
    out = []

    def add(name, place, label, rooms, note="", coop="", closed=False, url="", part=""):
        span = window(label, today)
        if not span or place not in REGIONS:
            return
        entry = dict(
            key="new:" + key + part,
            project=True,
            name=name,
            address=place,
            kreis=REGIONS[place],
            source=NAMES[key],
            url=url or URLS[key],
            when=label,
            start=span[0],
            end=span[1],
            roomLabel=rooms,
            note=note,
            coop=coop,
            closed=closed,
            point=midpoint(place),
            checked=today.isoformat(),
        )
        out.append(entry)

    def find(pattern, txt=body):
        m = re.search(pattern, txt, re.I)
        return m[1] if m else None

    if key == "wohn":
        cards = soup.select("article.nb-karte")
        if not cards:
            raise ValueError
        for a in cards:
            place = clean(a.select_one(".nb-ort"))
            if not place.startswith("Zürich-"):
                continue
            name = clean(a.select_one(".nb-name"))
            if not name or name.startswith(
                ("Siedlung Koch (ABZ)", "Birch Seebach Nord")
            ):
                continue
            facts = clean(a.select_one(".nb-fakten"))
            label = find(r"Bezug ab (" + WHEN + ")", facts)
            rooms = find(r"(\d+(?:[.,]\d+)?)\s*Zi\.", facts)
            provider = clean(a.select_one(".nb-genossenschaft"))
            text = clean(a)
            if re.search(r"nur Sanierung|reine Sanierung|keine Neubauten", text, re.I):
                continue
            if not label or not rooms or float(rooms.replace(",", ".")) < 5:
                continue
            if re.search(
                "Alterswohnungen|Studierenden|nur subventioniert|vollvermietet",
                text,
                re.I,
            ):
                continue
            closed = bool(
                re.search(
                    r"(?:Bewerbung|Anmeldung).{0,70}(?:geschlossen|abgeschlossen|vorbei)",
                    text,
                    re.I,
                )
            )
            anchor = a.get("id", "")
            if not re.fullmatch("projekt-[a-z0-9-]+", anchor):
                continue
            add(
                name[:95],
                place[7:],
                label,
                "bis " + rooms + " Zimmer",
                "Bewerbungsfenster prüfen",
                provider[:70] if "genossenschaft" in provider.lower() else "",
                closed,
                URLS[key] + "#" + anchor,
                ":" + anchor,
            )
        return out
    if key == "alt":
        for num, block in re.findall(
            r"Gebäude (\d+) Eigentümer (.*?)(?=Gebäude \d+ Eigentümer|$)", body
        ):
            label = find("Bauende/Bezug (" + WHEN + ")", block)
            if not label:
                continue
            sizes = re.findall(r"(\d+(?:[.,]5)?)-Zimmer-Wohnung", block)
            biggest = max((float(s.replace(",", ".")) for s in sizes), default=0)
            if biggest >= 5:
                add(
                    "Altwiesen · Gebäude " + num,
                    "Hirzenbach",
                    label,
                    f"bis {biggest:g} Zimmer",
                    block.split("Baubeginn")[0].strip()[:75],
                    part=":" + num,
                )
        if "Bauende/Bezug" not in body:
            raise ValueError
        return out
    if key.startswith("erst"):
        m = re.search(r"Verfügbar ab:\s*\d+\.\s*(" + WHEN + ")", body, re.I)
        if not m or not re.search("5[.]5 Zi", body) or "Zürich Stadt" not in body:
            raise ValueError
        place = "Schwamendingen" if key == "erst1" else "Affoltern"
        units = find(r"(\d+) Wohneinheiten")
        if units:
            add(
                "Neubau " + place + " · " + units + " Wohnungen",
                place,
                m[1],
                "bis 5.5 Zimmer",
                "Vorvermarktung · Details teils im Abo",
            )
        return out
    if key == "abz":
        matches = re.findall("Bezug Alle ab (" + WHEN + ")", body, re.I)
        if not matches:
            raise ValueError
        add(
            "Koch · ABZ",
            "Altstetten",
            matches[-1],
            "bis 5.5 Zimmer",
            "Hochhaus · Zeilenbau früher",
            "ABZ",
            "Zur Zeit kann sich niemand bewerben" in body
            or body.count("Abgeschlossen") >= 4,
        )
        return out
    if not re.search(r"5[.,]5[- ]Zimmer", body):
        raise ValueError
    if key == "fgz":
        label = find("Bezug Haus.{0,60}?ab (" + WHEN + ")")
        if not label:
            raise ValueError
        note = "Belegungsvorgaben prüfen"
        if "Externe Interessierte* 1. – 30. Juni 2027" in body:
            note = "Extern 1.–30. Juni 2027 nur bei Restangebot · Belegung prüfen"
        add("Grossalbis", "Friesenberg", label, "bis 6.5 Zimmer", note, "FGZ")
    if key == "birch":
        label = find("2. Etappe ab (" + WHEN + ")")
        if not label:
            raise ValueError
        add(
            "Birch Seebach Nord",
            "Seebach",
            label,
            "bis 5.5 Zimmer",
            "Restangebot prüfen",
            "Linth-Escher",
        )
    if key == "letzi":
        label = find("voraussichtlich ab (" + WHEN + ")")
        if not label:
            raise ValueError
        add(
            "Letzigarten",
            "Altstetten",
            label,
            "bis 6.5 Zimmer",
            "Vormerkung · Bezug in Etappen",
        )
    return out


def fetch_group(group):
    session = requests.Session()
    session.headers["User-Agent"] = AGENT
    try:
        r = session.get(
            urljoin(URLS[group[0]], "/robots.txt"), timeout=12, allow_redirects=False
        )
        if r.status_code not in (200, 404):
            return {}
        rules = Protego.parse(r.text if r.ok else "")
    except requests.RequestException:
        return {}
    pages = {}
    for key in group:
        url = URLS[key]
        if not rules.can_fetch(url, AGENT):
            continue
        delay = max(2, rules.crawl_delay(AGENT) or 0)
        if delay > 60:
            continue
        time.sleep(delay)
        try:
            r = session.get(url, timeout=18, allow_redirects=False)
            if r.status_code == 200:
                pages[key] = r.content
                if key == "birch":
                    status_url = urljoin(url, "/wohnen/angebot/preise-grundrisse")
                    if rules.can_fetch(status_url, AGENT):
                        time.sleep(delay)
                        status = session.get(
                            status_url, timeout=15, allow_redirects=False
                        )
                        if status.status_code == 200:
                            pages["birch_status"] = status.content
            elif r.status_code in (404, 410):
                pages[key] = b""
        except requests.RequestException:
            pass
    return pages


def refresh(feed, previous, today=None):
    today = today or datetime.now(ZoneInfo("Europe/Zurich")).date()
    groups = {}
    for k, url in URLS.items():
        groups.setdefault(urlsplit(url).hostname, []).append(k)
    pages = {}
    with ThreadPoolExecutor(6) as pool:
        for page in pool.map(fetch_group, groups.values()):
            pages.update(page)
    projects = []
    birch = clean(BeautifulSoup(pages.get("birch_status", ""), "html.parser"))
    for k, url in URLS.items():
        ok = True
        try:
            entries = parse(k, pages[k], today) if pages[k] else []
        except (KeyError, ValueError, TypeError, IndexError):
            ok = False
            entries = [
                dict(x, stale=True)
                for x in previous.get("projects", [])
                if x["source"] == NAMES[k]
                and x["checked"] >= (today - timedelta(days=7)).isoformat()
                and window(x["when"], today)
            ]
        if k == "birch" and entries and ok:
            entries[0]["closed"] = bool(
                re.search(
                    "Vermietungsfenster ist geschlossen|keine weiteren Bewerbungen",
                    birch,
                    re.I,
                )
            )
            entries[0]["note"] = (
                "Restangebot prüfen" if birch else "Bewerbungsstatus unbekannt"
            )
        projects.extend(entries)
        feed["sources"].append(
            dict(
                name=NAMES[k],
                url=url,
                count=len(entries),
                group="Neubau",
                pages=int(ok),
                note=(
                    "Projektseite geprüft"
                    if ok
                    else "Abruf oder Auswertung fehlgeschlagen"
                ),
            )
        )
    feed["projects"] = sorted(
        projects, key=lambda x: (x["closed"], x["start"], x["name"])
    )
