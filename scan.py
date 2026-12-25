import csv, json, re, time, os
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from concurrent.futures import ThreadPoolExecutor
import requests
from portals import PATHS, cards, imports
from bs4 import BeautifulSoup
from protego import Protego

sources = json.loads(Path("sources.json").read_text())
agent = "WohnRadar/1.0"
limit = int(os.getenv("MAX_CHF", "4000"))
pages = int(os.getenv("PAGES", "12"))
now = datetime.now(timezone.utc).isoformat(timespec="seconds")


def row(n, url, address, rooms, price, gross=False, extra="", area=None):
    if not rooms or urlsplit(url).scheme != "https":
        return
    price = int(float(price)) if price else None
    flags = []
    if not gross or not price:
        flags.append("Brutto prüfen")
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
    )


def parse(n, url, raw):
    if n == "Flatfox":
        for x in json.loads(raw)["results"]:
            if (
                x["offer_type"] == "RENT"
                and x["object_category"] == "APARTMENT"
                and x["city"].strip().lower() in ["zürich", "zurich", "zuerich"]
            ):
                yield row(
                    n,
                    urljoin(url, x["url"]),
                    x["public_address"],
                    x["number_of_rooms"],
                    x["rent_gross"] or x["price_display"],
                    bool(x["rent_gross"]),
                    str(x["description"])
                    + (" swap" if x.get("is_swap") else "")
                    + (" befristet" if x.get("is_temporary") else ""),
                    x["surface_living"],
                )
        return
    soup = BeautifulSoup(raw, "html.parser")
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
                    )
                    if record:
                        record["Hinweise"] = (
                            "Suchseite · erfasst beim Anbieter "
                            + str(x.get("created_at") or "?")[:10]
                            + " · Aktualität prüfen"
                        )
                        yield record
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
        if not rooms and not alt:
            continue
        costs = re.findall(r"CHF\s*([0-9][’'., ]?\d{3,5}|\d{3})(?!\d)", t)
        price = re.sub(r"\D", "", costs[-1]) if costs else None
        area = re.findall(r"(\d+(?:[.,]\d+)?)\s*m(?:²| 2)", t)
        addr = re.search("Adresse (.+?) (?:Fläche|Zimmer)", t)
        address = addr[1] if addr else (a.find("p") or a).get_text(" ", strip=True)[:95]
        if n == "Alle" and not re.search(r"\b80\d\d Zürich\b", address):
            continue
        yield row(
            n,
            link,
            address,
            alt[1] if alt else rooms[-1],
            price,
            False,
            t,
            area[-1] if area else None,
        )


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

            if r.status_code != 200:
                raise ValueError("HTTP " + str(r.status_code))
            return r.content.decode("utf8", "replace")

        rules = Protego.parse(get(urljoin(url, "/robots.txt")))
        delay = max(2, rules.crawl_delay(agent) or 0)

        def fetch(u):
            if not rules.can_fetch(u, agent):
                raise ValueError("robots.txt")
            return get(u)

        if n == "Flatfox":
            total = json.loads(fetch(url))["count"]
            offsets = list(range(max(0, total - 100), -1, -100))[:pages]
            urls = [url + "&offset=" + str(o) for o in offsets]
            status = f"Letzte bis zu {100*len(urls)} von {total} CH-Einträgen"
        else:
            urls = [url]
            status = "Erste Seite"
            if n in ("Home", "Alle"):
                page = 1 + (int(time.time() // 14400) % 3)
                if page > 1:
                    urls = [url + "?pageNum=" + str(page)]
                    status = f"Seite {page} von 3 im Wechsel"
            if n == "ImmoYou":
                status += " · Link zur Suchseite"
            if n in PATHS:
                status += " · Inseratekarten"
        for u in urls:
            if n == "Flatfox":
                time.sleep(delay)
            raw = fetch(u)
            count += 1
            if (
                n in PATHS
                and "please enable javascript" in raw.lower()
                and len(BeautifulSoup(raw, "html.parser").get_text(strip=True)) < 250
            ):
                status = "JavaScript erforderlich"

            for r in parse(n, u, raw):
                if r:
                    rows[r["Link"]] = r
        if not rows:
            status += " · keine auswertbaren Inserate"
    except Exception as e:
        status = f"Unvollständig · {str(e)[:105]}"
    if n in PATHS:
        local, files, errors = imports(n, url, row)
        if files:
            status += (
                f" · {len(rows)} online, {len(local)} importiert ({errors} Dateifehler)"
            )
            rows = {**local, **rows}
    return n, rows, status, count


def report(results, out):
    out.mkdir(exist_ok=True)
    path = out / "archiv.json"
    archive = json.loads(path.read_text()) if path.exists() else {}
    seen = set()
    lines = [
        "# Wohnungsradar Zürich",
        f"{now} · 5.5 Zimmer · bis CHF {limit}",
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
            if (
                link not in seen
                or (
                    r["Zimmer"] != 5.5
                    and "widersprüchliche Zimmerzahl" not in r["Hinweise"]
                )
                or (r["CHF"] or 0) > limit
            ):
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
