"""Generate the minimal public GitHub Pages feed from online results only."""

import json, os, re
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit
import scan
import expansion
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
    allowed = {
        **scan.sources,
        **{projects.NAMES[k] + " · PDF": url for k, url in projects.URLS.items()},
    }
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
    managers = {}
    for name, rows, _, _ in results:
        for link in rows:
            origins.setdefault(link, []).append(name)
            if rows[link].get("management"):
                managers.setdefault(link, set()).add(rows[link]["management"])
            items.pop(link, None)
    for name, rows, status, count in results:
        note = status
        if status.startswith("Unvollständig"):
            code = re.search(r"HTTP \d{3}|robots.txt", status)
            note = code[0] if code else "Abruf fehlgeschlagen"
        states.append(dict(name=name, count=len(rows), pages=count, note=note))
        if name not in coops.URLS:
            states[-1].update(
                url=allowed[name], overlap=sum(len(origins[k]) > 1 for k in rows)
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
                    urlsplit(u).hostname.removeprefix("www.") for u in allowed.values()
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
                providers=list(
                    dict.fromkeys(origins[link] + sorted(managers.get(link, [])))
                ),
                address=r["Adresse"][:95],
                rooms=r["Zimmer"],
                area=float(str(r["m2"]).replace(",", ".")),
                price=r["CHF"],
                note=r["Hinweise"],
                leaseUnchecked=bool(r.get("leaseUnchecked")),
                first=old.get(link, {}).get("first", stamp),
                seen=stamp,
            )
            if name == "Tauschwohnung":
                items[link]["kreis"] = r["kreis"]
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


def identify_flats(feed, previous):
    """Match portal records before publishing and before deciding what is new."""
    cutoff = (datetime.fromisoformat(feed["updated"]) - timedelta(days=30)).isoformat()
    history = {
        k: v for k, v in previous.get("flatHistory", {}).items() if v["seen"] >= cutoff
    }
    rows = [
        r
        for r in feed["items"]
        if r["rooms"] >= 5 and r["area"] >= 120 and 0 < r["price"] <= scan.limit
    ]
    aliases = {r["url"]: [fingerprint(lease_key(r["url"]))] for r in rows}
    by_zip = {}
    zip_streets = {}
    net_keys = {}
    for r in rows:
        street = r["address"].split(",")[0].strip().casefold()
        street = re.sub(r"str\.?(?=\s*\d)", "strasse", street)
        street = re.sub(r"\s+", " ", street)
        spec = (float(r["rooms"]), float(r["area"]))
        if re.search(r"[a-zäöü] \d+[a-z]?$", street):
            key = (street, *spec)
            aliases[r["url"]].append(fingerprint(str((*key, float(r["price"])))))
            if 0 < r.get("netRent", 0) < r["price"]:
                net_key = fingerprint(str((*key, float(r["netRent"]))))
                net_keys.setdefault(net_key, set()).add(aliases[r["url"]][-1])
            elif "Brutto prüfen" in r.get("note", ""):
                aliases[r["url"]].append(fingerprint("net:" + aliases[r["url"]][-1]))
        day = r.get("published") or r.get("portalSeen")
        zipcode = re.search(r"\b80\d\d\b", r["address"])
        if (
            day
            and zipcode
            and (len(aliases[r["url"]]) > 1 or re.fullmatch(r"80\d\d zürich", street))
        ):
            key = (zipcode[0], *spec, float(r["price"]), day, bool(r.get("swap")))
            by_zip.setdefault(key, []).append(r)
    # Only use a postcode match with a common publication date and no
    # competing address, move-in date or multiple candidates per source.
    for key, candidates in by_zip.items():
        streets = {
            aliases[r["url"]][1] for r in candidates if len(aliases[r["url"]]) > 1
        }
        postcode_key = fingerprint(str(key))
        saved = history.get(postcode_key, {})
        if saved.get("street"):
            streets.add(saved["street"])
        moves = {r["moveIn"] for r in candidates if r.get("moveIn")}
        if (
            len(streets) > 1
            or len(moves) > 1
            or len({r["source"] for r in candidates}) != len(candidates)
        ):
            continue
        for r in candidates:
            aliases[r["url"]].append(postcode_key)
        if streets:
            zip_streets[postcode_key] = next(iter(streets))
    for r in rows:
        keys = aliases[r["url"]]
        if r.get("netRent") and len(keys) > 1:
            keys.extend(
                fingerprint("net:" + k)
                for k, values in net_keys.items()
                if values == {keys[1]}
            )

    # A swap site often gives only the city district. Require an unambiguous
    # match with an explicit swap and identical gross rent, rooms and area.
    swaps = {}
    for r in rows:
        if r.get("kreis") and r.get("swap"):
            swaps.setdefault(
                (r["kreis"], r["rooms"], r["area"], r["price"]), []
            ).append(r)
    for matches in swaps.values():
        direct = [r for r in matches if r.get("source") == "Tauschwohnung"]
        other = [r for r in matches if r.get("source") != "Tauschwohnung"]
        if (
            len(direct) == 1
            and other
            and len({r["address"] for r in other}) == 1
            and len({r["source"] for r in other}) == len(other)
        ):
            aliases[direct[0]["url"]].extend(aliases[r["url"]][0] for r in other)

    # Connected components allow A and C to match through a third portal B.
    parents = {}

    def root(k):
        while parents.get(k, k) != k:
            k = parents[k]
        return k

    for keys in aliases.values():
        for k in keys.copy():
            if k in history:
                keys.append(history[k]["id"])
        for k in keys[1:]:
            parents[root(k)] = root(keys[0])
    groups = {}
    for r in rows:
        groups.setdefault(root(aliases[r["url"]][0]), []).append(r)
    keep = []
    for group in groups.values():
        keys = {k for r in group for k in aliases[r["url"]]}
        past = [history[k] for k in keys if k in history]
        uid = min((p["id"] for p in past), default=min(keys))
        first = min([r["first"] for r in group] + [p["first"] for p in past])
        seen = max(r["seen"] for r in group)
        partial = any(r.get("swapShare") for r in group) or any(
            p.get("partial") for p in past
        )
        entry = dict(id=uid, first=first, seen=seen)
        if partial:
            entry["partial"] = True
        for k in keys:
            history[k] = (
                dict(entry, street=zip_streets[k]) if k in zip_streets else entry
            )
        if partial:
            continue
        for r in group:
            r.update(flatId=uid, first=first)
            keep.append(r)
    feed["items"] = keep
    feed["flatHistory"] = history
    print(len({r["flatId"] for r in keep}), "eindeutige Wohnungen")


def save(results, previous, project_data, directory):
    path = Path("docs/flats.json")
    results.extend(project_data.get("pdfResults", []))
    feed = public(results, previous, datetime.now(timezone.utc))
    locations.locate(feed, previous)
    listing_info.annotate(feed, previous, results, scan.fixed_term)
    identify_flats(feed, previous)
    feed["directory"] = directory
    feed["projects"] = project_data["projects"]
    feed["sources"].extend(project_data["sources"])
    feed["_origins"] = {}
    for name, rows, _, _ in results:
        for link in rows:
            feed["_origins"].setdefault(link, []).append(name)
    expansion.statistics(feed, previous)
    del feed["_origins"]
    path.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + "\n")
    print(len(feed["items"]), "Angebote einschliesslich früherer Sichtungen")
    for s in feed["sources"]:
        print(s["name"], s["count"], s["note"])


if __name__ == "__main__":
    os.environ["PUBLIC_RUN"] = "1"
    path = Path("docs/flats.json")
    previous = json.loads(path.read_text()) if path.exists() else {}
    project_data = {"sources": []}
    today = datetime.now(timezone.utc).date().isoformat()
    with ThreadPoolExecutor(2) as background, ThreadPoolExecutor(8) as pool:
        directory = background.submit(
            expansion.directory, previous, scan.sources.values(), today
        )
        task = background.submit(projects.refresh, project_data, previous)
        results = list(
            pool.map(
                lambda n: rental_api.collect(n, scan.row, scan.limit, scan.scan),
                scan.sources,
            )
        )
        task.result()
        from search_mail import merge

        merge(results, os.getenv("RADAR_ALERTS"))
        save(results, previous, project_data, directory.result())
