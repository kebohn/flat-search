"""Resolve public Zurich addresses once on the runner with geo.admin.ch."""
import json
import re
from urllib.parse import urlencode
from urllib.request import urlopen

SEARCH = "https://api3.geo.admin.ch/rest/services/ech/SearchServer?"


def keys(address):
    street = re.sub(r"str\.(?=\s|\d)", "strasse", address.split(",")[0], flags=re.I)
    street = re.sub(r"\s+80\d\d Zürich$", "", street.strip())
    if re.fullmatch(r"[\w. '-]{2,65}\s+\d{1,4}[a-zA-Z]?", street):
        yield "address", street.casefold()
    code = re.search(r"\b(80\d{2})\s+Z(?:ü|ue|u)rich\b", address, re.I)
    if code:
        yield "zipcode", code[1]


def lookup(kind, value):
    query = value + " Zürich" if kind == "address" else value
    url = SEARCH + urlencode(dict(type="locations", origins=kind, searchText=query, sr=4326, limit=5))
    with urlopen(url, timeout=6) as response:
        hits = json.load(response)["results"]
    for hit in hits:
        a = hit["attrs"]
        label = re.sub("<[^>]+>", "", a["label"]).strip().casefold()
        if kind == "address":
            if not re.fullmatch(re.escape(value) + r"\s+80\d\d zürich", label):
                continue
        elif label != value + " - zürich":
            continue
        if 47.30 < a["lat"] < 47.45 and 8.43 < a["lon"] < 8.64:
            return dict(lat=round(a["lat"], 6), lon=round(a["lon"], 6), kind=kind)


def locate(feed, previous):
    cache = {}
    for item in previous.get("items", []):
        point = item.get("point")
        for key in keys(item["address"]):
            if point and point["kind"] == key[0]:
                cache[key] = point
    budget = 40
    for item in feed["items"]:
        for key in keys(item["address"]):
            if key not in cache and budget:
                budget -= 1
                try:
                    cache[key] = lookup(*key)
                except (OSError, ValueError, KeyError, TypeError):
                    cache[key] = None
            if cache.get(key):
                item["point"] = cache[key]
                break
