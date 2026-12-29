import csv, json, re, time, os
from zoneinfo import ZoneInfo
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from concurrent.futures import ThreadPoolExecutor
import requests
import coops
import expansion
import listing_info
import extra
from portals import PATHS, cards, imports
from bs4 import BeautifulSoup
from protego import Protego

sources = {**json.loads(Path("sources.json").read_text()), **extra.URLS, **coops.URLS}
agent = "WohnRadar/1.0"
limit = int(os.getenv("MAX_CHF", "4000"))
pages = int(os.getenv("PAGES", "12"))
now = datetime.now(timezone.utc).isoformat(timespec="seconds")


def lease_text(text):
    import unicodedata
    from html import unescape

    text = unescape(str(text))
    if "<" in text:
        text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
    text = (
        unicodedata.normalize("NFKC", text)
        .casefold()
        .replace("\xad", "")
        .replace("\u200b", "")
    )
    text = re.sub(r"\bbe[-\s]+frist", "befrist", text)
    text = re.sub(
        r"\b(?:nicht|ohne|kein\w*)\s+(?:eine?\s+)?(?:befrist\w*|zeitlich begrenzt|zwischenmiet\w*|zwischennutzung)\b",
        "",
        text,
    )
    text = re.sub(
        r"\b(?:bewerb\w*|anmeld\w*|besichtigung\w*|eingabefrist|antworten|rückmeldung|unterlagen|angebote? gültig|garagenplatz|parkplatz)\b[^.!?]{0,40}?\bbis\b",
        "",
        text,
    )
    return " ".join(text.split())


_END = (
    r"(?:(?:zum|ende|mitte|anfang|maximal|spätestens)\s+)*(?:\d{1,2}[./]\s*(?:\d{1,2}[./]|[a-zäöü]+)|20\d{2}\b|(?:"
    + "|".join(listing_info.MONTHS)
    + r")\b)"
)


def fixed_term(text):
    t = lease_text(text)
    return bool(
        re.search(
            r"\b(?:befrist\w*|zeitmiet\w*|zwischen[- ]?(?:miet\w*|nutzung\w*)|temporär\w*|temporaer\w*|temporary|temporarily|fixed[- ]term|short[- ]term|zeitlich (?:limitiert|begrenzt)|auf zeit|durée déterminée|temporaire|tempo determinato)\b"
            r"|\b(?:mietdauer|miete|mietende|mietzeit|mietvertrag|vermietung|vermieten|mieten|verfügbar|mietbar|ab|vom|von|nur)\b.{0,55}?\bbis\s+"
            + _END
            + r"|\b(?:nur|maximal|höchstens|für maximal|für genau) (?:für )?\d+ (?:monate|wochen|jahre)\b"
            r"|\b(?:mietdauer|mietzeit)\s*:?\s*\d{1,2} (?:monate|wochen|jahre)\b"
            r"|\b(?:vertragsende|mietende|mietvertrag endet|mietverhältnis endet|rückgabe der wohnung)\s*:?\s*(?:am |per |auf den )?"
            + _END
            + r"|\b(?:limited until|available (?:only )?until|lease ends|à louer jusqu['’]au|disponible jusqu['’]au)\s+\w+"
            r"|\b(?:mietdauer|mietzeit|vermietung|mietvertrag)\s*:?\s*(?:vom |ab )?"
            + listing_info.DATE
            + r"\s*[-–—]\s*"
            + listing_info.DATE,
            t,
        )
    )


def possible_term(text):
    t = lease_text(text)
    if re.search(r"\b(?:unbefrist\w*|unbegrenzte mietdauer|auf unbestimmte zeit)\b", t):
        return False
    return bool(
        re.search(
            r"\bbis\s+"
            + _END
            + r"|\b(?:für|auf) (?:ca\.? )?(?:\d+|ein|eine|zwei|drei|sechs|zwölf) (?:monate?|wochen?|jahre?)\b|\b(?:übergangslösung|zwischennutz\w*|short stay|auf begrenzte zeit)\b|"
            + listing_info.DATE
            + r"\s*[-–—]\s*"
            + listing_info.DATE,
            t,
        )
    )


def rentumo_text(raw):
    # Only the listing itself, never related offers, site-wide notices or FAQs.
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or "")
        except ValueError:
            continue
        for ad in data if isinstance(data, list) else [data]:
            if (
                isinstance(ad, dict)
                and ad.get("@type") in ("Apartment", "Residence", "House")
                and ad.get("description")
            ):
                return str(ad.get("name", "")) + " " + str(ad["description"])
    return ""


def check_details(rows, fetch, delay):
    attempted = read = 0
    for url, r in rows.items():
        if not matches(r):
            continue
        r["leaseUnchecked"] = True
        if (
            attempted >= 12
            or delay > 10
            or not url.startswith("https://rentumo.ch/inserate/")
        ):
            continue
        time.sleep(delay)
        attempted += 1
        try:
            text = rentumo_text(fetch(url))
        except (requests.RequestException, ValueError) as error:
            if str(error) in ("HTTP 403", "HTTP 429"):
                attempted = 12
            continue
        if not text:
            continue
        read += 1
        r.pop("leaseUnchecked")
        r.update(listing_info.details(text))
        if fixed_term(text):
            r["Hinweise"] += ", Befristet"
        elif possible_term(text):
            r["leaseHint"] = True
    return read


def row(n, url, address, rooms, price, gross=False, extra="", area=None):
    if not rooms or urlsplit(url).scheme != "https":
        return
    price = float(price) if price else None
    if price and price.is_integer():
        price = int(price)
    flags = []
    if not gross or not price:
        flags.append("Brutto prüfen")
    if fixed_term(extra):
        flags.append("Befristet")
    if re.search(
        r"\b(?:subventioniert\w*|wohnungstausch|tauschwohnung|befristet\w*|swap)\b",
        extra,
        re.I,
    ):
        flags.append("Bedingungen prüfen")
    return dict(
        Quelle=n,
        Adresse=address or "Zürich",
        Zimmer=float(str(rooms).replace(",", ".")),
        CHF=price,
        m2=area,
        Hinweise=", ".join(flags),
        Link=url,
        leaseHint=possible_term(extra),
        **listing_info.details(extra),
    )


def parse(n, url, raw):
    if n == "Flatfox":
        for x in json.loads(raw)["results"]:
            if (
                x["offer_type"] == "RENT"
                and x["object_category"] == "APARTMENT"
                and (x.get("city") or "").strip().lower()
                in ["zürich", "zurich", "zuerich"]
            ):
                entry = row(
                    n,
                    urljoin(url, x["url"]),
                    x["public_address"] or f'{x.get("zipcode","")} Zürich',
                    x["number_of_rooms"],
                    x["rent_gross"] or x["price_display"],
                    bool(x["rent_gross"]),
                    " ".join(
                        str(x.get(k) or "")
                        for k in ("description_title", "public_title", "description")
                    )
                    + (" swap" if x.get("is_swap") else "")
                    + (" befristet" if x.get("is_temporary") else ""),
                    x["surface_living"],
                )
                agency = (
                    (x.get("agency") or {}).get("name", "")
                    if isinstance(x.get("agency"), dict)
                    else ""
                )
                if (
                    entry
                    and agency
                    and re.search(
                        "genossenschaft|^ABZ$|^Wogeno|^ASIG|^FGZ$", agency, re.I
                    )
                ):
                    entry["Genossenschaft"] = agency[:80]
                yield listing_info.enrich(entry, x)
        return
    soup = BeautifulSoup(raw, "html.parser")
    if n in extra.URLS:
        yield from extra.parse(n, soup, row)
        return
    if n in PATHS:
        yield from cards(n, url, soup, row)
        return
    if n == "ImmoYou":
        for tag in soup.select('script[data-type="svelte-data"]'):
            for item in json.loads(json.loads(tag.string)["body"])["data"].get(
                "listing_ids", []
            ):
                x = item["details"]
                if x["offer_type"] == "rent":
                    address = " ".join(
                        str(x[k])
                        for k in ("route", "street_number", "postcode", "sub_locality")
                        if x.get(k)
                    )
                    record = row(
                        n,
                        url + "#" + str(x["id"]),
                        address,
                        x["number_of_rooms"],
                        x["gross_rent_monthly"],
                        True,
                        area=x["living_surface"],
                        extra=x.get("short_description_html") or "",
                    )
                    if record:
                        record["Hinweise"] += (
                            "Suchseite · erfasst beim Anbieter "
                            + str(x.get("created_at") or "?")[:10]
                            + " · Aktualität prüfen"
                        )
                        yield listing_info.enrich(record, x)
        return
    for a in soup.select("a[href]"):
        link = urljoin(url, a["href"]).split("?")[0]
        if not re.search(
            r"/(?:mieten|rent|detail|details|listing|immobilien/show)/\d+/?$|-\d{6,}/?$",
            link,
        ):
            continue
        t = " ".join(a.stripped_strings).replace("½", ".5")
        rooms = re.findall(
            r"(?<![\d.])(\d{1,2}(?:[.,]5)?)\s*[- ]?\s*(?:Zimmer|rooms|Zi\.)", t, re.I
        )
        alt = re.search(r"Zimmer\s+(\d+(?:[.,]5)?)\s+Preis", t)
        if n == "Home" and a.find("span"):
            specs = " ".join(s.get_text(" ", strip=True) for s in a.select("span"))
            rooms = re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:rooms|Zimmer)", specs, re.I)
        if not rooms and not alt:
            continue
        costs = re.findall(r"CHF\s*([0-9][’'., ]?\d{3,5}|\d{3})(?!\d)", t)
        price = re.sub(r"\D", "", costs[-1]) if costs else None
        area = re.findall(r"(\d+(?:[.,]\d+)?)\s*m(?:²| 2)", t)
        if n == "Home" and a.find("span"):
            area = re.findall(r"(\d+(?:[.,]\d+)?)\s*m(?:²| 2)", specs)
        addr = re.search("Adresse (.+?) (?:Fläche|Zimmer)", t)
        address = addr[1] if addr else (a.find("p") or a).get_text(" ", strip=True)[:95]
        if n == "Alle" and not re.search(r"\b80\d\d Zürich\b", address):
            continue
        result = row(
            n,
            link,
            address,
            alt[1] if alt else rooms[-1],
            price,
            False,
            t,
            area[-1] if area else None,
        )
        if result:
            result["_images"] = [i["src"] for i in a.select("img[src]")[:2]]
            yield result


CITY_LIST = "https://vermietungen.stadt-zuerich.ch/stzh-public-object-list"


def city_pages(fetch, delay, client, at):
    name = "Stadt Zürich"
    root = sources[name]
    rows = {}
    notices = []
    queue = [root]
    checked = 0
    failed = False
    link = False
    for page in queue:
        if checked:
            time.sleep(delay)
        try:
            raw = fetch(page)
        except (requests.RequestException, ValueError) as err:
            if str(err) == "robots.txt":
                notices.append("robots.txt")
            failed = True
            continue
        checked += 1
        site = BeautifulSoup(raw, "html.parser")
        for block in site.select("stzh-show"):
            start = block.get("show-from-date")
            end = block.get("hide-from-date")
            if (start and start > at.isoformat()) or (end and end <= at.isoformat()):
                block.decompose()
                continue
            m = re.search(
                r"nächsten Wohnungen.{0,60}?(\d{1,2}\. [A-Za-zäöü]+ 20\d{2})",
                coops.text(block),
                re.I,
            )
            if m:
                notices.append("Nächste Ausschreibung am " + m[1])
        for a in site.select("[href]"):
            target = urljoin(page, a["href"])
            if target.startswith(root.replace("/de/", "/web/de/")[:-5] + "/"):
                target = target.replace("/web/de/", "/de/", 1)
            if target == CITY_LIST:
                link = True
            if (
                target.startswith(root[:-5] + "/")
                and target.endswith(".html")
                and target not in queue
                and len(queue) < 6
            ):
                queue.append(target)
        data, _ = coops.extract(name, str(site), row, page)
        rows.update(data)
    if not checked:
        return name, {}, " · ".join(notices or ["Stadtseite nicht erreichbar"]), 0
    if link:
        try:
            r = client.get(CITY_LIST, timeout=15, allow_redirects=False)
            dest = urlsplit(urljoin(CITY_LIST, r.headers.get("Location", "")))
            if r.is_redirect and (
                dest.hostname == "login.stadt-zuerich.ch"
                or dest.path.startswith("/login/")
            ):
                notices.append("E-Vermietung leitet zur Anmeldung weiter")
            elif r.status_code == 200:
                checked += 1
                data, _ = coops.extract(name, r.content, row, CITY_LIST)
                rows.update(data)
                if not data:
                    notices.append("Keine Inserate aus der E-Vermietung auslesbar")
            else:
                notices.append(f"E-Vermietung HTTP {r.status_code}")
        except requests.RequestException:
            notices.append("E-Vermietung nicht erreichbar")
    if failed:
        notices.append("Teilabruf fehlgeschlagen")
    note = " · ".join(dict.fromkeys(notices)) or (
        "Öffentliche Inserate" if rows else "Keine öffentlichen Inserate erkannt"
    )
    return name, rows, note, checked


class RenderError(ValueError):
    """Only use fixed, public status messages here."""


def wait_for_offers(page, name):
    from playwright.sync_api import TimeoutError as BrowserTimeout

    try:
        page.wait_for_function(
            r"""({name, selector}) => {
              const text = document.body?.innerText || '';
              if (/Performing security verification|Verify you are human|Sicherheitsüberprüfung läuft/i.test(text))
                return true;
              if(name === 'Newhome'){
                return [...document.querySelectorAll(selector)].some(a => {
                  let node=a;
                  for(let i=0;node && i<5;i++,node=node.parentElement){
                    if(/CHF/i.test(node.innerText) && /Zimmer|Zi\./i.test(node.innerText)) return true;
                  }
                  return false;
                }) || /keine (?:passenden )?(?:Treffer|Suchergebnisse|Inserate) gefunden/i.test(text);
              }
              return [...document.querySelectorAll(selector)].some(el =>
                !el.querySelector('.react-loading-skeleton,[aria-busy="true"]') &&
                el.innerText.trim().length > 5) ||
                /keine (?:freien? )?(?:Wohnungen|Mietobjekte|Objekte) (?:frei|verfügbar|vorhanden)/i.test(text);
            }""",
            arg={"name": name, "selector": expansion.DYNAMIC[name]},
            timeout=75000 if name == "BG Zurlinden" else 35000,
        )
    except BrowserTimeout:
        raise RenderError("Browser · Angebotsbereich nicht geladen") from None
    check = page.locator("body").inner_text()
    if re.search(
        "Performing security verification|Verify you are human|Sicherheitsüberprüfung läuft",
        check,
        re.I,
    ):
        raise RenderError("Browser · Sicherheitsprüfung")


def ron_market(url, selector='a[href*="/market/posts/"]'):
    import shutil
    from playwright.sync_api import sync_playwright

    chrome = (
        os.getenv("CHROME_BIN")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
    )
    if not chrome:
        raise ValueError("Browser fehlt")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=chrome,
            env={k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ},
            proxy=(
                {"server": os.environ["HTTPS_PROXY"]}
                if os.getenv("HTTPS_PROXY")
                else None
            ),
        )
        try:
            page = browser.new_page()
            page.route(
                "**/*",
                lambda r: (
                    r.abort()
                    if r.request.resource_type in ("image", "media", "font")
                    else r.continue_()
                ),
            )
            resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
            name = next(
                (x for x in ("Newhome", "BG Zurlinden") if sources[x] == url), None
            )
            if name and resp and resp.status != 200:
                note = f"Browser · HTTP {resp.status}"
                if resp.status == 403 and "cloudflare" in page.content().lower():
                    note += " · Cloudflare"
                raise RenderError(note)
            if not resp or resp.status != 200:
                raise ValueError("Markt nicht verfügbar")
            if name:
                wait_for_offers(page, name)
                if name == "BG Zurlinden":
                    return page.content()
            else:
                page.wait_for_selector(selector, state="attached", timeout=35000)
            for _ in range(3):
                page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
                page.wait_for_timeout(1500)
            return page.content()
        finally:
            browser.close()


def markets(n, fetch, delay):
    rows = {}
    requests_done = 0
    deadline = time.monotonic() + 850
    note = []
    candidates = {}
    seen = set()
    full = bool(os.getenv("BACKFILL"))

    def read(u):
        nonlocal requests_done
        if time.monotonic() > deadline:
            raise ValueError("Zeitlimit")
        if requests_done:
            time.sleep(delay)
        requests_done += 1
        return BeautifulSoup(fetch(u), "html.parser")

    try:
        for u in extra.page_urls(n, full):
            soup = read(u)
            if n == "Ron Orp" and not soup.select_one('a[href*="/market/posts/"]'):
                soup = BeautifulSoup(ron_market(u), "html.parser")
            if n in ("Tutti", "Anibis"):
                keys = {a["href"] for a in soup.select('a[href^="/de/vi/"]')}
                candidates.update(extra.tutti_candidates(soup, limit, n))
            else:
                keys = {
                    a["href"]
                    for a in soup.select(
                        'a[href^="/expose/"], a[href*="/market/posts/"]'
                    )
                }
                for r in extra.market_cards(n, soup, row):
                    if r and matches(r):
                        rows[r["Link"]] = r
            if not keys or not keys - seen:
                note.append("Keine weiteren Karten erkannt")
                break
            seen.update(keys)
            if n == "Tauschwohnung" and not soup.select_one(
                'a[href$="page=' + str(requests_done + 1) + '"]'
            ):
                break
    except Exception as e:
        note.append(
            str(e)
            if isinstance(e, ValueError)
            and re.fullmatch(r"HTTP \d{3}|robots.txt", str(e))
            else "Listenabruf unvollständig"
        )
    if n == "Tauschwohnung":
        candidates = {k: True for k in rows}
    checked = 0
    verified = set()
    for link in sorted(candidates, key=candidates.get, reverse=True)[
        : 60 if full else 3
    ]:
        try:
            soup = read(link)
            if n in ("Tutti", "Anibis"):
                item = extra.tutti_detail(link, soup, row, n)
                if item:
                    rows[link] = item
            elif not extra.swap_detail(rows[link], soup, fixed_term, possible_term):
                continue
            verified.add(link)
            checked += 1
        except (
            ValueError,
            requests.RequestException,
            TypeError,
            AttributeError,
        ) as exc:
            if str(exc) in ("HTTP 429", "HTTP 403", "robots.txt", "Zeitlimit"):
                note.append(str(exc))
                break
            continue
    if n == "Tauschwohnung":
        rows = {k: r for k, r in rows.items() if k in verified and matches(r)}
    note.insert(0, f"{len(seen)} Inseratelinks")
    if candidates:
        note.append(f"{checked}/{len(candidates)} Detailprüfungen")
    return n, rows, " · ".join(note), requests_done


def scan(n):
    url = sources[n]
    rows = {}
    count = 0
    status = ""
    try:
        client = requests.Session()
        client.headers.update({"User-Agent": agent})

        def get(u):
            if urlsplit(u).netloc != urlsplit(url).netloc:
                raise ValueError("Fremde Domain")
            r = client.get(u, timeout=18, allow_redirects=False)

            if urlsplit(u).path == "/robots.txt":
                for _ in range(3):
                    if (
                        r.status_code not in (301, 302, 303, 307, 308)
                        or not r.is_redirect
                    ):
                        break
                    target = urljoin(r.url, r.headers["Location"])
                    if (
                        urlsplit(target).scheme != "https"
                        or urlsplit(target).netloc != urlsplit(url).netloc
                    ):
                        raise ValueError("Fremde Domain")
                    r = client.get(target, timeout=18, allow_redirects=False)
            if r.status_code == 404 and urlsplit(u).path == "/robots.txt":
                return ""
            if r.status_code != 200:
                raise ValueError("HTTP " + str(r.status_code))
            return r.content.decode("utf8", "replace")

        rules = Protego.parse(get(urljoin(url, "/robots.txt")))
        delay = max(2, rules.crawl_delay(agent) or 0)

        def fetch(u):
            if not rules.can_fetch(u, agent):
                raise ValueError("robots.txt")
            return get(u)

        if n == "Stadt Zürich":
            return city_pages(
                fetch, delay, client, datetime.now(ZoneInfo("Europe/Zurich"))
            )
        if n in ("Tutti", "Anibis", "Tauschwohnung", "Ron Orp"):
            return markets(n, fetch, delay)
        if n in coops.URLS:
            if n in expansion.DYNAMIC:
                if not rules.can_fetch(url, agent):
                    raise ValueError("robots.txt")
                raw = ron_market(url, expansion.DYNAMIC[n])
            else:
                raw = fetch(url)

            def detail(link):
                if delay > 30:
                    raise ValueError("Zeitlimit")
                time.sleep(delay)
                return fetch(link)

            if n in ("BVK", "Helvetia", "Mobimo", "ImmoSky", "H&B Real Estate"):
                data, summary, total = expansion.agency(n, raw, row, detail)
                return n, data, summary, total
            rows, status = coops.extract(n, raw, row)
            if (
                not rows
                and n != "BG Zurlinden"
                and n in (*coops.DIRECT, *coops.MANAGERS)
            ):
                signal = expansion.openings(raw)
                status = {
                    "launch": "Vermietungsstart prüfen",
                    "open": "Bewerbung prüfen",
                    "empty": "Keine freien Wohnungen gemeldet",
                }.get(signal, status)
                if status.startswith("Keine auswertbare") and re.search(
                    "Warteliste|Mietgesuch|Mietinteresse|Bewerbungsformular", raw, re.I
                ):
                    status = "Warteliste oder Bewerbung direkt prüfen"
                if n == "Stiftung Einfach Wohnen":
                    status = "Wohnungen über Flatfox"
            pdf, info, checked = expansion.documents(
                n, url, raw, client, rules, delay, row
            )
            if n in coops.DIRECT and delay <= 30:
                target = expansion.follow_link(url, raw)
                if target:
                    try:
                        more = detail(target)
                        checked += 1
                        additional, summary = coops.extract(n, more, row, page=target)
                        if additional or (
                            not rows and summary.startswith("Keine freien")
                        ):
                            status = summary
                        rows.update(additional)
                        other, note, visits = expansion.documents(
                            n, target, more, client, rules, delay, row
                        )
                        pdf.update(other)
                        checked += visits
                        info += " · Unterseite geprüft" + note
                    except (requests.RequestException, ValueError):
                        info += " · Unterseite nicht erreichbar"
            rows.update(pdf)
            if pdf:
                status = "Öffentliche Inserate"
            if not rows and "smg-layout-solution-loader" in raw:
                status = "Eingebettet über " + (
                    "ImmoScout24" if n == "Graphis" else "Homegate"
                )
            return n, rows, status + info, 1 + checked
        if n == "Flatfox":
            first = fetch(url)
            data = json.loads(first)
            total = data["count"]
            size = len(data["results"])
            if not size:
                return n, {}, "Leere API-Antwort", 1
            for entry in parse(n, url, first):
                if entry:
                    rows[entry["Link"]] = entry
            count = 1
            # Newest records first, including the last partial page.
            offsets = list(reversed(range(size, total, size)))
            if not os.getenv("BACKFILL"):
                offsets = offsets[: max(0, pages - 1)]
            urls = [url + "&offset=" + str(o) for o in offsets]
            deadline = time.monotonic() + 1200
            status = f"{count} von {(total+size-1)//size} CH-Seiten"
        else:
            urls = [url]
            status = "Erste Seite"
            if n in extra.URLS:
                urls = extra.page_urls(n, bool(os.getenv("BACKFILL")))
                status = f"Seiten 1–{len(urls)}" if len(urls) > 1 else "Erste Seite"
            if n in ("Home", "Alle") and os.getenv("BACKFILL"):
                urls = [url, url + "?pageNum=2", url + "?pageNum=3"]
                status = "Seiten 1–3"
            elif n in ("Home", "Alle"):
                page = int(
                    os.getenv(
                        "SEARCH_PAGE",
                        1
                        + sum(
                            datetime.now(ZoneInfo("Europe/Zurich")).hour >= h
                            for h in [13, 19]
                        ),
                    )
                )
                if page > 1:
                    urls = [url + "?pageNum=" + str(page)]
                    status = f"Seite {page} von 3 im Wechsel"
            if n == "ImmoYou":
                status += " · Link zur Suchseite"
            if n in PATHS:
                status += " · Inseratekarten"
        previous_start = time.monotonic()
        for u in urls:
            if n == "Flatfox" and time.monotonic() > deadline:
                status += " · Zeitlimit"
                break
            if count:
                time.sleep(
                    max(0, delay - (time.monotonic() - previous_start))
                    if n == "Flatfox"
                    else delay
                )
            previous_start = time.monotonic()
            if n == "Newhome":
                if not rules.can_fetch(u, agent):
                    raise ValueError("robots.txt")
                raw = ron_market(u, expansion.DYNAMIC[n])
                status = "Browser · geladene Inseratekarten"
            else:
                raw = fetch(u)
            count += 1
            if n == "Flatfox":
                status = f"{count} von {(total+size-1)//size} CH-Seiten"
            if (
                n in PATHS
                and n != "Newhome"
                and "please enable javascript" in raw.lower()
                and len(BeautifulSoup(raw, "html.parser").get_text(strip=True)) < 250
            ):
                status = "JavaScript erforderlich"

            for r in parse(n, u, raw):
                if r:
                    old = rows.get(r["Link"])
                    if old and "Befristet" in old["Hinweise"]:
                        continue
                    rows[r["Link"]] = r
        if not rows:
            status += " · keine auswertbaren Inserate"
    except RenderError as e:
        status = str(e)
    except Exception as e:
        status = f"Unvollständig · {str(e)[:105]}"
    if n == "Rentumo" and rows:
        number = check_details(rows, fetch, delay)
        status += f" · {number} Detailtexte geprüft"
    if n in PATHS and not os.getenv("PUBLIC_RUN"):
        local, files, errors = imports(n, url, row)
        if files:
            status += (
                f" · {len(rows)} online, {len(local)} importiert ({errors} Dateifehler)"
            )
            rows = {**local, **rows}
    return n, rows, status, count


def matches(r):
    if "Befristet" in r["Hinweise"]:
        return False
    try:
        area = float(str(r["m2"]).replace(",", "."))
        rooms = float(r["Zimmer"])
        rent = float(r["CHF"])
    except (ValueError, TypeError):
        return False
    if not (rooms >= 5 and area >= 120 and 0 < rent <= limit):
        return False
    address = r["Adresse"]
    if re.search(
        r"Zürich[ -](?:Flughafen|Airport)|Zürichsee|Zürichstrasse.*\b(?!80)\d{4}\b",
        address,
        re.I,
    ):
        return False
    # Home.ch supplies street-only addresses on the city-specific results page.
    if r["Quelle"] == "Tauschwohnung" and re.fullmatch(
        r"Zürich, Kreis (?:[1-9]|1[0-2])", address
    ):
        return True
    if r["Quelle"] == "Rentumo" and address.endswith(", Zürich"):
        return True
    if r["Quelle"] == "Home" and not re.search(r"\b\d{4}\b", address):
        return True
    return bool(re.search(r"\b80\d\d\s+Z(?:ü|ue|u)rich\b", address, re.I))


def report(results, out):
    out.mkdir(exist_ok=True)
    path = out / "archiv.json"
    archive = json.loads(path.read_text()) if path.exists() else {}
    seen = set()
    lines = [
        "# Wohnungsradar Zürich",
        f"{now} · ab 5 Zimmer · ab 120 m² · bis CHF {limit}",
        "",
        "| Quelle | Seiten | Erkannt | Status |",
        "|---|---:|---:|---|",
    ]
    for n, rows, status, count in results:
        lines.append(f"| [{n}]({sources[n]}) | {count} | {len(rows)} | {status} |")
        for link, r in rows.items():
            if link in seen:
                continue
            seen.add(link)
            old = archive.get(link, {})
            archive[link] = dict(**r, Erstmals=old.get("Erstmals", now), Zuletzt=now)
    path.write_text(json.dumps(archive, indent=2, ensure_ascii=False, sort_keys=True))
    lines += [
        "",
        "## Im aktuellen Lauf gefunden",
        "",
        "Preisangaben und Verfügbarkeit beim Anbieter prüfen. Neu bedeutet erstmals erfasst.",
        "",
    ]

    def safe(x):
        s = str(x or "")
        return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s

    with (out / "wohnungen.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        cols = "Quelle Adresse Zimmer CHF m2 Hinweise Link Erstmals Zuletzt".split()
        w.writerow(cols)
        hits = 0
        groups = {}
        for link, r in sorted(archive.items(), key=lambda i: i[1]["CHF"] or 999999):
            w.writerow([safe(r[k]) for k in cols])
            if link not in seen or not matches(r):
                continue
            street = r["Adresse"].split(",")[0].lower().replace("str.", "strasse")
            key = (
                (street, r["CHF"], str(r["m2"]))
                if re.search(r"[a-z] +[0-9]", street) and r["CHF"] and r["m2"]
                else link
            )
            if key in groups:
                lines[groups[key]] += f" · [{r['Quelle']}](<{link}>)"
                continue
            groups[key] = len(lines)
            hits += 1
            addr = re.sub(r"[^\w .,-]", " ", r["Adresse"])
            lines.append(
                f"- {'**Neu** ' if r['Erstmals']==now else ''}{addr} · CHF {r['CHF'] or '?'} · {r['Hinweise']} [{r['Quelle']}](<{link}>)"
            )
        if not hits:
            lines.append("Keine passenden Inserate in den auswertbaren Daten.")
    md = "\n".join(lines) + "\n"
    (out / "README.md").write_text(md)
    print(md[:1900])
    return len(seen)


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as pool:
        if not report(pool.map(scan, sources), Path("data")):
            raise SystemExit("Alle Quellen ohne auswertbare Daten")
