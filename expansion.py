"""Public housing directories, provider cards and rental documents."""

import json
import re
import time
import subprocess
import sys
from urllib.parse import urlsplit, urljoin

import requests
from bs4 import BeautifulSoup
from protego import Protego
import coops

WBG = "https://www.wbg-zh.ch/mitglieder/mitgliederliste/"
AGENT = "WohnRadar/1.0"
DYNAMIC = {
    "BVK": ".listing-thumb",
    "Helvetia": ".listing-thumb",
    "Mobimo": 'a[href*="/aktuelle-angebote/"]',
    "ImmoSky": 'a[href*="/kaufen-mieten/1"]',
    "BG Zurlinden": ".sec-freie-mietobjekte figure, .mietobjekte_wrapper .col-item",
    "Newhome": 'a[href*="/de/mieten/"][href*="/detail/"]',
}


def members(html, known):
    match = re.search(r"\bvar\s+dataFromPhp\s*=\s*", html)
    if not match:
        raise ValueError("Verzeichnisformat")
    data = json.JSONDecoder().raw_decode(html[match.end() :])[0]["members"]
    domains = {urlsplit(u).hostname.removeprefix("www.") for u in known}
    # Former domains and links already covered by a canonical URL.
    domains.update(
        {"bg-frohheim.ch", "wohnenzuerich.ch", "dasdreieck.ch", "fd.stzh.ch"}
    )
    found = {}
    local = 0
    for member in data:
        fields = member["paths"]
        org = (fields["relCompany"]["value"] or {}).get("paths", {})
        location = fields["apartment_location"]["value"] or ""
        if org.get("city_c", {}).get("value") != "Zürich" and not re.search(
            r"(?:^|[,;/]\s*)Zürich(?:$|[,;/])", location
        ):
            continue
        local += 1
        host = urlsplit(org.get("website", {}).get("value") or "").hostname
        if not host or not re.fullmatch(r"[a-z0-9.-]+\.ch", host):
            continue
        if host.removeprefix("www.") in domains:
            continue
        name = org["company_c"]["value"]
        if name and not re.search(
            r"Alterswohnung|Alterskollektiv|Wohnpflege|Student|Jugendwohn|ab 60|Studierende",
            name,
            re.I,
        ):
            found[host] = {"name": name[:100], "url": "https://" + host + "/"}
    if not local:
        raise ValueError("Keine Ortsangaben")
    return dict(
        total=len(data),
        local=local,
        candidates=sorted(found.values(), key=lambda x: x["name"]),
    )


def directory(previous, known, today):
    old = previous.get("directory", {})
    if old.get("date", "")[:7] == today[:7]:
        return old
    try:
        with requests.Session() as s:
            s.headers["User-Agent"] = AGENT
            r = s.get(urljoin(WBG, "/robots.txt"), timeout=12, allow_redirects=False)
            if r.status_code not in (200, 404):
                raise ValueError()
            rules = Protego.parse(r.text if r.ok else "")
            delay = max(2, rules.crawl_delay(AGENT) or 0)
            if delay > 60 or not rules.can_fetch(WBG, AGENT):
                raise ValueError()
            time.sleep(delay)
            page = s.get(WBG, timeout=25, allow_redirects=False)
            if page.status_code != 200:
                raise ValueError()
            return dict(members(page.content.decode(), known), date=today)
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return dict(old, stale=True)


def agency(n, raw, row, detail):
    soup = BeautifulSoup(raw, "html.parser")
    sel = {
        "BVK": ".listing-thumb",
        "Helvetia": ".listing-thumb",
        "H&B Real Estate": 'a[href^="/de/offer/detail"]',
        "ImmoSky": 'a[href^="/de/kaufen-mieten/"]',
        "Mobimo": 'a[href*="/aktuelle-angebote/"]',
    }[n]
    results = {}
    checked = 0
    cards = soup.select(sel)
    for card in cards:
        t = coops.normalize(coops.text(card)).replace("㎡", "m²")
        a = card.select_one("a[href]") if card.name != "a" else card
        if (
            not a
            or not coops.CITY.search(t)
            or not re.search(r"Wohnung|Wohnen|Maisonette|Duplex|Loft", t, re.I)
        ):
            continue
        link = urljoin(coops.URLS[n], a["href"])
        if (
            not link.startswith("https://" + urlsplit(coops.URLS[n]).netloc + "/")
            or "?" in link
        ):
            continue
        addr = coops.CITY.search(t)[0]
        rooms = coops.ROOM.search(t)
        size = coops.SIZE.search(t)
        price = coops.MONEY.search(t)
        if n in ("Helvetia", "BVK"):
            price = re.search(r"Mieten ([\d’']+) CHF", t)
            addr = (
                ", ".join(
                    coops.text(x) for x in card.select(".listing-thumb-title__location")
                )
                or addr
            )
        elif n == "H&B Real Estate":
            rooms = re.search(r"Anzahl Zimmer: ([\d.,]+)", t)
            if not re.search("miete:", t, re.I):
                continue
        elif n == "Mobimo":
            rooms = re.search(r"m² (\d+(?:[.,]\d)?)$", t)
            if "(Monatlich)" not in t:
                continue
        if not rooms or not price or float(rooms[1].replace(",", ".")) < 5:
            continue
        rent = int(re.sub(r"\D", "", price[1]))
        if not size and n in ("BVK", "Helvetia") and checked < 6 and rent <= 4000:
            checked += 1
            try:
                page = BeautifulSoup(detail(link), "html.parser")
                body = coops.text(page.select_one("main") or page)
                size = re.search(
                    r"(?:Wohnfläche|Nutzfläche Wohnung)[: ]+([\d,.]+)\s*m[²2]",
                    body,
                    re.I,
                )
                t += " " + body
            except (requests.RequestException, ValueError):
                break
        if not size or re.search(
            r"subventioniert|bereits vermietet|reserviert|WG-Zimmer", t, re.I
        ):
            continue
        item = row(n, link, addr, rooms[1], rent, False, t, size[1])
        if item:
            results[link] = item
    return results, f"{len(cards)} Karten · {checked} Detailabrufe", 1 + checked


def pdf_links(url, soup):
    for a in soup.select("a[href]"):
        link = urljoin(url, a["href"])
        if (
            link.startswith("https://" + urlsplit(url).netloc + "/")
            and link.lower().endswith(".pdf")
            and "?" not in link
            and "#" not in link
            and re.search(
                r"preisliste|mietzins|mietpreis|wohnungsangebot|wohnungsübersicht|wohnungsliste|grundriss|wohnungsinserat|mietwohnungen",
                link + " " + coops.text(a),
                re.I,
            )
        ):
            yield link


def labelled_lines(page):
    """Read aligned columns only when each header identifies exactly one field."""
    header = None
    for line in page.splitlines():
        cells = re.split(r"\s{2,}|\t", line.strip())
        if len(cells) >= 4 and any("brutto" in x.lower() for x in cells):
            header = None
            positions = []
            for pattern in (
                r"Adresse|Liegenschaft",
                r"Zimmer|Zi\.?",
                r"Wohnfläche(?: \[?m[²2]\]?)?",
                r"Brutto(?:miete|mietzins)?(?: \[?CHF\]?)?",
            ):
                cols = [
                    i for i, h in enumerate(cells) if re.fullmatch(pattern, h, re.I)
                ]
                if len(cols) == 1:
                    positions.append(cols[0])
            if len(positions) == 4:
                header = len(cells), positions
                continue
        if header and len(cells) == header[0]:
            addr, rooms, area, rent = (cells[i] for i in header[1])
            if (
                re.fullmatch(r"\d+(?:[.,]\d+)?", rooms)
                and re.fullmatch(r"\d+(?:[.,]\d+)?", area)
                and re.fullmatch(r"(?:CHF )?\d['’ .]?\d{3}(?:[.](-|–|00))?", rent)
            ):
                status = " ".join(
                    cells[i] for i in range(len(cells)) if i not in header[1]
                )
                yield f"{addr} {rooms} Zimmer {area} m² Bruttomiete {rent} {status}"
                continue
        yield line


def pdf_rows(n, url, pages, row):
    records = {}
    for i, page in enumerate(pages, 1):
        if re.search(
            r"\bbefristet\w*|subventioniert|wohnungstausch|tauschwohnung", page, re.I
        ):
            continue
        for j, line in enumerate(labelled_lines(page)):
            t = coops.normalize(" ".join(line.split()))
            city = coops.CITY.search(t)
            price = re.search(
                r"Brutto(?:miete|mietzins)?[: ]+(?:CHF )?(\d['’ .]?\d{3})(?!\d)",
                t,
                re.I,
            )
            if (
                not city
                or not price
                or re.search(r"reserviert|vermietet|verkauft|gewerbe", t, re.I)
            ):
                continue
            if not all(
                len(rx.findall(t)) == 1 for rx in (coops.ROOM, coops.CITY, coops.SIZE)
            ):
                continue
            street = re.search(
                r"([\w.-]+(?:strasse|weg|platz|gasse|allee|quai|rain|ring) \d+\w*),? $",
                t[: city.start()],
                re.I,
            )
            if not street:
                continue
            link = f"{url}#page={i}&row={j+1}"
            item = row(
                n,
                link,
                street[1] + ", " + city[0],
                coops.ROOM.search(t)[1],
                re.sub(r"\D", "", price[1]),
                True,
                t,
                coops.SIZE.search(t)[1],
            )
            if item:
                records[link] = item
    return records


def documents(n, url, html, session, rules, delay, row):
    if ".pdf" not in html.lower() or delay > 30:
        return {}, "", 0
    links = list(dict.fromkeys(pdf_links(url, BeautifulSoup(html, "html.parser"))))[:2]
    records = {}
    readable = checked = 0
    for link in links:
        if not rules.can_fetch(link, AGENT):
            continue
        time.sleep(delay)
        checked += 1
        try:
            with session.get(link, stream=True, timeout=12, allow_redirects=False) as r:
                if r.status_code != 200:
                    continue
                data = bytearray()
                for chunk in r.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > 6000000:
                        break
            if not data.startswith(b"%PDF-") or len(data) > 6000000:
                continue
            proc = subprocess.run(
                [sys.executable, "-I", "-c", PDF_WORKER],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=14,
                env={},
                check=True,
            )
            pages = json.loads(proc.stdout)
            if any(t.strip() for t in pages):
                readable += 1
                records.update(pdf_rows(n, link, pages, row))
        except (
            ValueError,
            requests.RequestException,
            subprocess.SubprocessError,
            OSError,
        ):
            continue
    return records, (f" · {readable}/{len(links)} PDF lesbar" if links else ""), checked


PDF_WORKER = """
import resource, sys, io, json
resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
from pypdf import PdfReader
r=PdfReader(io.BytesIO(sys.stdin.buffer.read()))
print(json.dumps([p.extract_text(extraction_mode='layout')[:40000] for p in r.pages[:20]]))
"""


def openings(raw):
    """Avoid treating generic navigation or historical projects as a launch."""
    soup = BeautifulSoup(raw, "html.parser")
    for node in soup.select("footer, header, nav, script, style"):
        node.decompose()
    t = coops.text(soup.select_one("main") or soup)
    if coops.EMPTY.search(t):
        return "empty"
    if re.search(
        r"\b(?:Vermietungsstart|Erstvermietung (?:ab|startet)|Bewerbungsstart|Bewerbungsfenster (?:ist )?offen)\b",
        t,
        re.I,
    ):
        return "launch"
    if re.search(
        r"\b(?:jetzt bewerben|zur Wohnungsbewerbung|Wohnung frei ab)\b", t, re.I
    ):
        return "open"
    return ""


def statistics(feed, previous):
    # A temporary disappearance must not trigger another project alert.
    known = set(previous.get("knownProjects", []))
    prior = {r["key"]: r for r in previous.get("projects", [])}
    known.update(prior)
    for r in feed.get("projects", []):
        key = r["key"]
        if not r.get("closed") and not r.get("stale"):
            if "projects" in previous and (
                key not in known or prior.get(key, {}).get("closed")
            ):
                r["alertAt"] = feed["updated"]
            known.add(key)
    feed["knownProjects"] = sorted(known)
    old = {s["name"]: s for s in previous.get("sources", [])}
    stamp = feed["updated"][:10]
    matches = {}
    for item in feed["items"]:
        if item["seen"] != feed["updated"]:
            continue
        key = item.get("flatId") or item["url"]
        names = matches.setdefault(key, set())
        names.add(item["source"])
        names.update(
            p
            for p in item.get("providers", [])
            if p in feed.get("_origins", {}).get(item["url"], [])
        )
    for s in feed["sources"]:
        name = s["name"]
        prev = old.get(name, {})
        if s.get("group") != "Neubau":
            s["hits"] = sum(name in names for names in matches.values())
            s["exclusive"] = sum(names == {name} for names in matches.values())
        state = s["note"].split(" · ")[0]
        if state in (
            "Vermietungsstart prüfen",
            "Bewerbung prüfen",
            "Öffentliche Inserate",
        ) and prev.get("note", "").startswith("Keine freien Wohnungen"):
            s["opened"] = stamp
        elif prev.get("opened") and not s["note"].startswith("Keine freien Wohnungen"):
            s["opened"] = prev["opened"]


def follow_link(url, raw):
    root = urlsplit(url)
    for a in BeautifulSoup(raw, "html.parser").select("a[href]"):
        target = urlsplit(urljoin(url, a["href"]))
        if (
            target.scheme == "https"
            and target.netloc == root.netloc
            and not target.query
            and target.path.rstrip("/") != root.path.rstrip("/")
            and re.fullmatch(r"/[a-zA-Z0-9_./-]+", target.path)
            and not target.path.endswith(".pdf")
            and re.fullmatch(
                r"(?:Freie (?:Mietobjekte|Objekte|Wohnungen)|Wohnungsangebote|Mietangebote|Erstvermietung|Aktuelle Wohnungsangebote)",
                coops.text(a),
                re.I,
            )
        ):
            return target._replace(fragment="").geturl()
