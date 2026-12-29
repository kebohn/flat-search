"""Read only Newhome alerts from a dedicated inbox. Never persist the message."""

import requests
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import mail_setup
import portals
import scan

DETAIL = re.compile(
    r"/de/mieten/(?:immobilien/)?wohnung/(?:[a-z0-9-]+/)?ort-zuerich/"
    r"(?:[0-9]{1,2}(?:[.,][05])?-zimmer/)?detail/[0-9]{5,12}"
)


def public_link(href):
    try:
        u = urlsplit(href)
    except ValueError:
        return None
    if u.scheme != "https" or u.netloc.lower() not in ("www.newhome.ch", "newhome.ch"):
        return None
    path = u.path.rstrip("/")
    if DETAIL.fullmatch(path):
        return "https://www.newhome.ch" + path


def offer(link, text):
    t = re.sub(r"(\d+)\s*½", r"\1.5", " ".join(text.split()))
    t = re.sub(r"CHF\s*/\s*Monat\s*:?", "CHF ", t, flags=re.I)
    if len(t) > 1800 or re.search(
        r"\b(?:subventioniert\w*|reserviert|vermietet|Nettomiete|WG-Zimmer)\b", t, re.I
    ):
        return
    fields = [
        list(rx.finditer(t))
        for rx in (portals.CITY, portals.ROOM, portals.AREA, portals.MONEY)
    ]
    if any(len(f) != 1 for f in fields):
        return
    city, rooms, area, money = (f[0] for f in fields)
    street = re.search("(" + portals.STREET + r"),?\s*$", t[: city.start()], re.I)
    address = (street[1] + ", " if street else "") + city[1] + " Zürich"
    r = scan.row(
        "Newhome",
        link,
        address,
        rooms[1],
        re.sub(r"\D", "", money[1]),
        False,
        t,
        area[1].replace(",", "."),
    )
    if r and scan.matches(r):
        # Do not forward arbitrary message snippets, descriptions or images.
        r["leaseUnchecked"] = True
        return {
            k: r[k]
            for k in (
                "Quelle",
                "Adresse",
                "Zimmer",
                "CHF",
                "m2",
                "Hinweise",
                "Link",
                "leaseHint",
                "leaseUnchecked",
                "swap",
                "newBuild",
            )
            if k in r
        }


def trusted(sender):
    return bool(re.fullmatch(r"[^@\s]+@(?:[a-z0-9-]+\.)*newhome\.ch", sender, re.I))


def parse_message(msg):
    if not trusted(msg.get("from", {}).get("address", "")):
        return {}
    html = msg.get("html") or []
    text = "".join(html) if html else msg.get("text", "")
    if len(text) > 750000:
        return {}
    rows = {}
    if not html:
        for block in re.split(r"\r?\n\s*\r?\n", text):
            urls = re.findall(r"https://\S+", block)
            if len(urls) == 1 and (link := public_link(urls[0])):
                if item := offer(link, block.replace(urls[0], "")):
                    rows[link] = item
        return rows
    soup = BeautifulSoup(text, "html.parser")
    for a in soup.select("a[href]"):
        link = public_link(a["href"])
        if not link:
            continue
        candidate = None
        for node in [a, *list(a.parents)[:9]]:
            if node.name in ("body", "html", "[document]"):
                break
            if any(
                public_link(x["href"]) not in (None, link)
                for x in node.select("a[href]")
            ):
                break
            body = node.get_text(" ", strip=True)
            if len(body) > 1800:
                break
            if scan.fixed_term(body):
                candidate = None
                break
            candidate = offer(link, body) or candidate
        if candidate:
            rows[link] = candidate
    return rows


def receive(secret):
    config = json.loads(secret)
    login = mail_setup.credentials(config, mail_setup.state())
    rows = {}
    start = time.monotonic()
    now = datetime.now(timezone.utc)
    with requests.Session() as client:

        def request(path, body=None):
            time.sleep(0.2)
            response = client.request(
                "POST" if body else "GET",
                "https://api.mail.tm/" + path,
                json=body,
                timeout=12,
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError("Mail service unavailable")
            return response.json()

        token = request("token", login)["token"]
        client.headers["Authorization"] = "Bearer " + token
        for page in (1, 2):
            data = request("messages?page=" + str(page))
            for meta in data["hydra:member"]:
                if time.monotonic() - start > 95:
                    return rows
                if not trusted(meta.get("from", {}).get("address", "")):
                    continue
                if not re.fullmatch("[a-zA-Z0-9-]{1,80}", meta["id"]):
                    continue
                stamp = datetime.fromisoformat(meta["createdAt"].replace("Z", "+00:00"))
                if not timedelta() <= now - stamp < timedelta(hours=24):
                    continue
                try:
                    message = request("messages/" + meta["id"])
                    for link, item in parse_message(message).items():
                        rows.setdefault(link, item)
                except (TypeError, AttributeError, KeyError):
                    continue
            if page * 30 >= data["hydra:totalItems"]:
                break
    return rows


def merge(results, path):
    if not path or not Path(path).is_file():
        return
    alerts = json.loads(Path(path).read_text())
    for i, (name, rows, note, count) in enumerate(results):
        if name != "Newhome":
            continue
        fresh = {
            k: v
            for k, v in alerts.items()
            if public_link(k) == k and v["Link"] == k and scan.matches(v)
        }
        # A live record takes precedence, including negative lease information.
        if note.startswith("Unvollständig"):
            note = "Webabruf fehlgeschlagen"
        results[i] = (
            name,
            {**fresh, **rows},
            f"{note} · Suchabo: {len(fresh)} passende Inserate",
            count,
        )
        break


if __name__ == "__main__":
    secret = os.getenv("RADAR_MAIL_TM")
    if secret:
        try:
            rows = receive(secret)
            with open(os.environ["RADAR_ALERTS"], "x", encoding="utf8") as out:
                json.dump(rows, out)
            print("Suchabo geprüft.")
        except Exception:
            print(
                "::warning::Mail.tm nicht abrufbar. Suchlauf ohne Postfach fortgesetzt."
            )
