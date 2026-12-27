"""Extract only display metadata. Never publish descriptions or pictures."""

import json, re, hashlib, subprocess, io, shutil
from datetime import date
from pathlib import Path
from PIL import Image, ImageOps
from concurrent.futures import ThreadPoolExecutor
import requests

# Stadt Zürich, Statistische Quartiere, WFS adm_statistische_quartiere_v
# https://data.stadt-zuerich.ch/dataset/geo_statistische_quartiere
POLYGONS = json.loads(Path(__file__).with_name("quartiere.json").read_text())


def district(point):
    if not point:
        return {}
    x, y = point["lon"] * 1e6, point["lat"] * 1e6
    for kreis, name, ring in POLYGONS:
        inside = False
        a, b = ring[-1]
        for c, d in ring:
            if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
                inside = not inside
            a, b = c, d
        if inside:
            return dict(kreis=kreis, quartier=name)
    return {}


MONTHS = "januar februar märz april mai juni juli august september oktober november dezember".split()
DATE = (
    r"(?:20\d\d-\d\d-\d\d|\d{1,2}[./]\s*(?:\d{1,2}[./]\s*|(?:"
    + "|".join(MONTHS)
    + r")\s+)20\d\d)"
)


def day(value):
    t = str(value).lower().strip()
    m = re.match(DATE, t)
    if not m:
        return
    try:
        if "-" in m[0]:
            return date.fromisoformat(m[0]).isoformat()
        d, mo, y = re.split(r"[./ ]+", m[0])
        return date(
            int(y), int(mo) if mo.isdigit() else MONTHS.index(mo) + 1, int(d)
        ).isoformat()
    except ValueError:
        return


def swap(text):
    t = re.sub(
        r"\b(?:kein\w*|nicht|ohne|no|not)\s+(?:nur\s+)?(?:eine?\s+)?(?:wohnungs[- ]?tausch|tausch\w*|swap)\b",
        "",
        text.lower(),
    )
    return bool(
        re.search(
            r"\b(?:wohnungs[- ]?tausch|tausch[- ]?wohnung\w*|nur (?:im |zum |gegen )?tausch|zum tausch|im tausch gegen|tauschen (?:wir )?unsere wohnung|wohnung (?:zu )?tauschen|(?:apartment |flat |home )?swap|échange d.appartement)\b",
            t,
        )
    )


def swap_wanted(text):
    """Only publish controlled labels from the request side of a swap."""
    starts = list(
        re.finditer(
            r"\b(?:ich suche|wir suchen|suche|gesucht|wunschwohnung|im tausch gegen|"
            r"im gegenzug suche ich|looking for|in exchange for|wanted|tauschen? gegen)\b"
            r"(?!\s+(?:eine?n? )?(?:nachmieter|tauschpartner|mitbewohner))",
            text,
        )
    )
    if not starts:
        return []
    # The offer may be described between a short intro and a detailed request.
    s = text[starts[-1].end() :][:600]
    s = re.split(
        r"\b(?:wir bieten|ich biete|meine wohnung|unsere wohnung|das angebot|"
        r"bei interesse|interested|we offer|our apartment|my apartment|the offer|kontakt)\b",
        s,
    )[0]
    if starts[-1][0] == "gesucht":
        before = re.search(
            r"\b(?:ab |mindestens )?[1-9](?:[.,]5|½)?[- ]?(?:zimmer(?:-wohnung)?|zi\.?)\s*$",
            text[: starts[-1].start()],
        )
        if before:
            s = before[0] + " " + s
    s = re.sub(r"(\d)½", r"\1.5", s).replace(",5", ".5")
    tags = []
    num = r"[1-9](?:\.5)?"
    rooms = re.search(
        rf"(?<![\d.])(?:(ab|min\.?|mind\.?|mindestens|minimum of|at least|bis|max\.?|maximal)\s*)?"
        rf"({num})(?:\s*(bis|[-–]|oder|or)\s*(grosse |große )?({num}))?\s*[- ]?\s*"
        r"(?:zimmer[n]?|zi|rooms?|pièces?)\b",
        s,
    )
    if rooms:
        limit, a, sep, large, b = rooms.groups()
        prefix = (
            ("bis " if limit.startswith(("bis", "max")) else "ab ") if limit else ""
        )
        if sep in ("oder", "or"):
            a += " oder " + ("grosse " if large else "") + b
        elif b:
            a += "–" + b
        tags.append(prefix + a + " Zi.")
    area = re.search(
        r"\b(ab|min\.?|mind\.?|mindestens|at least|bis|max\.?|maximal)?\s*(\d{2,3})\s*m[²2]\b",
        s,
    )
    if area:
        prefix = (
            ("bis " if area[1].startswith(("bis", "max")) else "ab ") if area[1] else ""
        )
        tags.append(prefix + area[2] + " m²")
    money = r"(?<!\d)(\d{1,2}['’ ]?\d{3}|\d{3})(?!\d)"
    discount = re.search(
        r"(min\.?|mindestens|mind\.?)?\s*(?:chf\s*)?"
        + money
        + r"(?:\.-)?\s*(?:chf\s*)?(?:günstiger|weniger|cheaper)",
        s,
    )
    budget = re.search(
        r"\b(max\.?|maximal|höchstens|bis(?: zu)?|up to|budget)\s*(?:miete|liegt bei)?\s*:?\s*(ca\.?\s*)?(?:chf\s*)?"
        + money
        + r"(?!\s*(?:m²|m2)\b)",
        s,
    )

    def francs(value):
        return "CHF " + f"{int(re.sub('[^0-9]', '', value)):,}".replace(",", "’")

    if discount:
        tags.append(
            ("mind. " if discount[1] else "") + francs(discount[2]) + " günstiger"
        )
    elif budget:
        tags.append("bis " + ("ca. " if budget[2] else "") + francs(budget[3]))
    districts = []
    for m in re.finditer(
        r"\b(?:kreise?n?|k)\s*((?:1[0-2]|[1-9])\b(?:\s*(?:\(enge\)\s*)?(?:/|,|oder|und)\s*(?:1[0-2]|[1-9])\b)*)",
        s,
    ):
        districts.extend(re.findall(r"\d+", m[1]))
    places = [
        name
        for name in dict.fromkeys(n for _, n, _ in POLYGONS)
        if name not in ("City", "Hard", "Werd")
        and re.search(r"\b" + re.escape(name.lower()) + r"\b", s)
    ]
    if "2 (enge)" in s and "Enge" in places and "2" in districts:
        districts[districts.index("2")] = "2 (Enge)"
        places.remove("Enge")
    if "8" in districts and "kreuzplatz" in s:
        districts[districts.index("8")] = "8 (Nähe Kreuzplatz)"
    if districts:
        places.insert(0, "Kreis " + "/".join(dict.fromkeys(districts)))
    if places:
        tags.append(
            (
                "bevorzugt "
                if re.search(r"bevorzugt|idealerweise|am liebsten", s)
                else ""
            )
            + " · ".join(places)
        )
    elif re.search(r"\bz(?:ü|ue|u)rich\b", s):
        tags.append("Zürich")
    if re.search(r"gross\w* balkon oder (?:einer? )?terrasse", s):
        tags.append("grosser Balkon oder Terrasse")
    if re.search(
        r"haustiere (?:müssen|sollten) erlaubt|haustiere sind erlaubt.{0,30}müsste es in deiner wohnung auch",
        text,
    ):
        tags.append("Haustiere erlaubt")
    return tags


def details(text, x=None):
    x = x or {}
    t = " ".join(str(text).lower().split())
    result = {}
    if (
        x.get("is_new_building") is True
        or x.get("new_building") is True
        or re.search(
            r"\b(?:neubauwohnung\w*|neubau|ersatzneubau|erstbezug im neubau)\b", t
        )
        and not re.search(r"\b(?:kein neubau|nach sanierung|neubau nebenan)\b", t)
    ):
        result["newBuild"] = True
    if swap(t) or x.get("is_swap") is True or x.get("is_exchange") is True:
        result["swap"] = True
        if wanted := swap_wanted(t):
            result["swapWanted"] = wanted
    if re.search(
        r"\b(?:flat[- ]share swap|wg[- ]anteil|zimmer in (?:einer |unserer )?wg|room in a shared (?:flat|apartment))\b",
        t,
    ):
        result["swapShare"] = True
    move = next(
        (
            day(x.get(k))
            for k in (
                "available_from",
                "moving_date",
                "available_date",
                "availableFrom",
                "availability_date",
                "available_from_date",
            )
            if day(x.get(k))
        ),
        None,
    )
    m = re.search(
        r"\b(?:verfügbar|bezug(?:stermin)?|bezugsbereit|frei|mietbeginn|available|einzug|per|ab|auf den)\s*[:\-]?\s*(?:ab |per |am |from )?("
        + DATE
        + r")",
        t,
    )
    if not move and m:
        move = day(m[1])
    if not move:
        mode = x.get("moving_date_type")
        if mode == "imm" or re.search(
            r"\b(?:ab sofort|sofort (?:frei|verfügbar|bezugsbereit)|(?:bezug|verfügbar|frei)\s*:?\s*sofort|available immediately)\b",
            t,
        ):
            move = "sofort"
        elif mode == "agr" or re.search(
            r"\b(?:nach vereinbarung|nach absprache|by agreement)\b", t
        ):
            move = "nach Vereinbarung"
    if move:
        result["moveIn"] = move
    for k in (
        "published",
        "published_at",
        "publication_date",
        "publishedAt",
        "date_published",
        "datePosted",
        "listed_at",
    ):
        if day(x.get(k)):
            result["published"] = day(x[k])
            break
    m = re.search(
        r"\b(?:inseriert|veröffentlicht|publiziert|aufgeschaltet|online seit)\s*:?\s*(?:am |seit )?("
        + DATE
        + r")",
        t,
    )
    if m and day(m[1]):
        result.setdefault("published", day(m[1]))
    if day(x.get("first_seen")):
        result["portalSeen"] = day(x["first_seen"])
    return result


def enrich(record, x):
    if record:
        record.update(
            details(
                (
                    x.get("description")
                    if x.get("is_swap") or x.get("is_exchange")
                    else ""
                ),
                x,
            )
        )
        images = x.get("images") or x.get("image_urls") or []
        if isinstance(images, list):
            record["_images"] = [
                i.get("url") if isinstance(i, dict) else i for i in images[:4]
            ]
    return record


def safe_image(url):
    if not isinstance(url, str):
        return False
    return bool(
        re.fullmatch(
            r"https://(?:media[0-9]*\.(?:homegate|immoscout24)\.ch|images\.flatfox\.ch)/[a-zA-Z0-9_./%-]+",
            url,
        )
    )


def read_picture(url):
    if not safe_image(url) or not shutil.which("tesseract"):
        return
    try:
        with requests.get(
            url, timeout=(4, 12), stream=True, allow_redirects=False
        ) as response:
            if response.status_code != 200 or not response.headers.get(
                "Content-Type", ""
            ).startswith("image/"):
                return
            data = io.BytesIO()
            for piece in response.iter_content(65536):
                data.write(piece)
                if data.tell() > 5_000_000:
                    return
        with Image.open(data, formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > 12000000:
                return
            im.thumbnail((1500, 1500))
            buf = io.BytesIO()
            ImageOps.autocontrast(im.convert("L")).save(buf, format="PNG")
        proc = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "deu+eng", "--psm", "11"],
            input=buf.getvalue(),
            capture_output=True,
            timeout=25,
            env={"OMP_THREAD_LIMIT": "1", "PATH": "/usr/local/bin:/usr/bin:/bin"},
        )
        if proc.returncode == 0:
            return " ".join(proc.stdout.decode(errors="ignore").split())
    except (
        OSError,
        ValueError,
        requests.RequestException,
        subprocess.TimeoutExpired,
        ImportError,
        Image.DecompressionBombError,
    ):
        return


FIELDS = (
    "netRent",
    "newBuild",
    "moveIn",
    "published",
    "portalSeen",
    "swap",
    "swapWanted",
    "swapShare",
)


def annotate(feed, previous, results, fixed):
    old = {x["url"]: x for x in previous.get("items", [])}
    records = {}
    for _, rows, _, _ in results:
        for url, r in rows.items():
            records.setdefault(url, []).append(r)
    todo = {}
    for item in feed["items"]:
        item.update(district(item.get("point")))
        url = item["url"]
        prior = old.get(url, {})
        for field in (*FIELDS, "pictureCheck"):
            if field == "netRent" and prior.get("price") != item.get("price"):
                continue
            if field in prior:
                item.setdefault(field, prior[field])
        images = []
        for record in records.get(url, []):
            for field in FIELDS:
                if record.get(field):
                    item[field] = record[field]
            for u in record.get("_images", []):
                if safe_image(u) and u not in images:
                    images.append(u)
        if not images:
            continue
        ids = [hashlib.sha256(u.encode()).hexdigest()[:20] for u in images[:2]]
        cached = item.get("pictureCheck", {})
        item["pictureCheck"] = {i: cached[i] for i in ids if i in cached}
        for i, u in zip(ids, images):
            if i not in cached and (i in todo or len(todo) < 24):
                todo.setdefault(i, (u, []))[1].append(item)

    def inspect(pair):
        i, (url, items) = pair
        text = read_picture(url)
        if text is None:
            return
        flags = []
        if swap(text):
            flags.append("swap")
        if fixed(text):
            flags.append("temporary")
        for item in items:
            item["pictureCheck"][i] = flags

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(inspect, todo.items()))
