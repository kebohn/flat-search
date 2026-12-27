"""Generate the minimal public GitHub Pages feed from online results only."""

import json, os, re
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit
import scan
import coops
import rental_api
import locations
import listing_info
import projects


def fingerprint(link):
    return sha256(link.encode()).hexdigest()[:24]


def lease_key(link):
    # The two Swiss portals also publish the same SMG listing ID.
    m = re.fullmatch(
        r"https://(?:www\.)?(?:homegate|immoscout24)\.ch/(?:de/)?(?:mieten|rent)/(4[0-9]{9})/?",
        link,
    )
    return "smg:" + m[1] if m else link


def public(results, previous, at):
    cutoff = (at - timedelta(hours=48)).isoformat(timespec="seconds")
    stamp = at.isoformat(timespec="seconds")
    old = {x["url"]: x for x in previous.get("items", []) if x["seen"] > cutoff}
    items = old.copy()
    excluded = {
        link
        for _, rows, _, _ in results
        for link, r in rows.items()
        if "Befristet" in r["Hinweise"]
    }
    # A missing detail page must not resurrect a confirmed short let.
    excluded.update(
        link
        for _, rows, _, _ in results
        for link, r in rows.items()
        if r.get("leaseUnchecked")
        and fingerprint(link) in previous.get("shortLetIds", [])
    )
    keys = {lease_key(link) for link in excluded}
    excluded.update(link for link in items if lease_key(link) in keys)
    for link in excluded:
        items.pop(link, None)
    hints = {
        lease_key(link)
        for _, rows, _, _ in results
        for link, r in rows.items()
        if r.get("leaseHint")
    }
    states = []
    origins = {}
    for name, rows, _, _ in results:
        for link in rows:
            origins.setdefault(link, []).append(name)
            items.pop(link, None)
    for name, rows, status, count in results:
        note = status
        if status.startswith("Unvollständig"):
            code = re.search(r"HTTP \d{3}|robots.txt", status)
            note = code[0] if code else "Abruf fehlgeschlagen"
        states.append(dict(name=name, count=len(rows), pages=count, note=note))
        if name not in coops.URLS:
            states[-1].update(
                url=scan.sources[name], overlap=sum(len(origins[k]) > 1 for k in rows)
            )
        if name in coops.URLS:
            states[-1].update(
                url=coops.URLS[name],
                group=(
                    "Genossenschaften"
                    if name in coops.DIRECT
                    else "Weitere Wohnungsangebote"
                ),
            )
        for link, r in rows.items():
            if (
                lease_key(link) in keys
                or not scan.matches(r)
                or "Import" in r["Hinweise"]
            ):
                continue
            host = urlsplit(link).hostname or ""
            if not any(
                host == d or host.endswith("." + d)
                for d in [
                    urlsplit(u).hostname.removeprefix("www.")
                    for u in scan.sources.values()
                ]
            ):
                continue
            if not link.startswith("https://") or "?" in link or "@" in link:
                continue
            if name == "ImmoYou":
                date = re.search(r"\d{4}-\d\d-\d\d", r["Hinweise"])
                if not date or date[0] < (at - timedelta(days=90)).date().isoformat():
                    continue
            items[link] = dict(
                url=link,
                source=name,
                providers=list(dict.fromkeys(origins[link])),
                address=r["Adresse"][:95],
                rooms=r["Zimmer"],
                area=float(str(r["m2"]).replace(",", ".")),
                price=r["CHF"],
                note=r["Hinweise"],
                leaseUnchecked=bool(r.get("leaseUnchecked")),
                first=old.get(link, {}).get("first", stamp),
                seen=stamp,
            )
            if name in coops.DIRECT or r.get("Genossenschaft"):
                items[link]["coop"] = r.get("Genossenschaft", name)
    for link, item in items.items():
        if lease_key(link) in hints:
            item["leaseHint"] = True
    blocked = sorted(
        {
            fingerprint(link)
            for _, rows, _, _ in results
            for link, r in rows.items()
            if link in excluded
            and r["Quelle"] == "Rentumo"
            and re.fullmatch(r"https://rentumo.ch/inserate/[a-zA-Z0-9-]+", link)
            and scan.matches(dict(r, Hinweise=""))
        }
    )
    return dict(
        updated=stamp, sources=states, items=list(items.values()), shortLetIds=blocked
    )


def save(results):
    path = Path("docs/flats.json")
    previous = json.loads(path.read_text()) if path.exists() else {}
    feed = public(results, previous, datetime.now(timezone.utc))
    locations.locate(feed, previous)
    listing_info.annotate(feed, previous, results, scan.fixed_term)
    projects.refresh(feed, previous)
    path.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + "\n")
    print(len(feed["items"]), "Angebote einschliesslich früherer Sichtungen")
    for s in feed["sources"]:
        print(s["name"], s["count"], s["note"])


if __name__ == "__main__":
    os.environ["PUBLIC_RUN"] = "1"
    with ThreadPoolExecutor(8) as pool:
        save(
            list(
                pool.map(
                    lambda n: rental_api.collect(n, scan.row, scan.limit, scan.scan),
                    scan.sources,
                )
            )
        )
