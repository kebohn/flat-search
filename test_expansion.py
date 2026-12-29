from unittest import TestCase
import json
from bs4 import BeautifulSoup
import expansion as ex
import scan
import extra
import coops


class ExpansionTests(TestCase):
    def test_directory(self):
        def org(host, city):
            c = dict(
                website={"value": host},
                city_c={"value": city},
                company_c={"value": "Baugenossenschaft"},
            )
            return {
                "paths": {
                    "relCompany": {"value": {"paths": c}},
                    "apartment_location": {"value": ""},
                }
            }

        data = {
            "members": [
                org("http://www.angebot.ch", "Zürich"),
                org("http://test.ch", "Zürich"),
                org("http://testb.ch", "Bern"),
                org("http://127.0.0.1", "Zürich"),
            ]
        }
        d = ex.members(
            "var dataFromPhp = " + json.dumps(data) + ";", ["https://test.ch/wohnungen"]
        )
        self.assertEqual(
            [x["url"] for x in d["candidates"]], ["https://www.angebot.ch/"]
        )
        self.assertEqual(
            ex.directory({"directory": {"date": "2026-12-01"}}, [], "2026-12-29"),
            {"date": "2026-12-01"},
        )

    def test_pdf(self):
        line = "Testweg 3, 8048 Zürich 5½ Zimmer 123 m² Bruttomiete CHF 3’890"

        def extract(text):
            return list(
                ex.pdf_rows(
                    "GBL", "https://www.gbl.ch/liste.pdf", [text], scan.row
                ).values()
            )

        self.assertTrue(scan.matches(extract(line)[0]))
        for suffix in (" reserviert", " befristet", " 4 Zimmer", " 62 m²"):
            self.assertFalse(extract(line + suffix))
        self.assertFalse(extract(line.replace("Bruttomiete", "Nettomiete")))
        self.assertFalse(extract(line.replace("123", "\n123")))
        self.assertFalse(scan.matches(extract(line.replace("3’890", "4’900"))[0]))

    def test_table(self):
        page = "Adresse  Zimmer  Wohnfläche m²  Bruttomiete CHF  Status\nTestweg 5, 8002 Zürich  5.5  140  3’900  frei\nTestweg 10, 8002 Zürich  6  130  3500  reserviert"
        rows = ex.pdf_rows("GBL", "https://www.gbl.ch/liste.pdf", [page], scan.row)
        self.assertEqual([r["CHF"] for r in rows.values()], [3900])

    def test_links(self):
        raw = '<a href="https://other.ch/preise.pdf">Mietpreise</a><a href="/mietpreise.pdf">PDF</a><a href="/frei">Freie Wohnungen</a>'
        url = "https://test.ch/"
        self.assertEqual(
            list(ex.pdf_links(url, BeautifulSoup(raw, "html.parser"))),
            [url + "mietpreise.pdf"],
        )
        self.assertEqual(ex.follow_link(url, raw), url + "frei")
        self.assertIsNone(ex.follow_link(url, raw.replace("/frei", "//other.ch/frei")))

    def test_portal(self):
        self.assertEqual(len(extra.page_urls("Anibis", True)), 12)
        url = extra.URLS["Anibis"]
        soup = BeautifulSoup(
            "<h1>Wohnung</h1>Preis CHF 3'790.- pro Monat PLZ 8048 Zimmer 5.5 Fläche 130 Adresse Testweg 3, 8048 Zürich",
            "html.parser",
        )
        r = extra.tutti_detail(url, soup, scan.row, "Anibis")
        self.assertEqual(r["Quelle"], "Anibis")
        self.assertTrue(scan.matches(r))

    def test_dynamic(self):
        raw = """<div class="listing-thumb"><a href="/de/listing/122/">Mieten 3’900 CHF</a><span>5 ½ Zimmer-Wohnung</span><b class="listing-thumb-title__location">Testweg 10</b><b class="listing-thumb-title__location">8048 Zürich</b></div>"""
        for name in ("Helvetia", "BVK"):
            rows, _, count = ex.agency(
                name, raw, scan.row, lambda u: "Wohnfläche: 135 m²"
            )
            self.assertEqual(count, 2)
            self.assertTrue(scan.matches(next(iter(rows.values()))))
            self.assertFalse(
                ex.agency(
                    name, raw.replace("8048 Zürich", "8952 Schlieren"), scan.row, None
                )[0]
            )

    def test_agencies(self):
        for name, link, body in [
            (
                "H&B Real Estate",
                "/de/offer/detail--1",
                "8048 Zürich Wohnung Fläche: 135 m² Anzahl Zimmer: 5.5 Nettomiete: CHF 3'500/pro Monat",
            ),
            (
                "Mobimo",
                "/de/immobilien/aktuelle-angebote/1",
                "Wohnen Miete CHF 3’760.- (Monatlich) Testweg 1, 8048 Zürich 128 ㎡ 5",
            ),
            (
                "ImmoSky",
                "/de/kaufen-mieten/123/",
                "8048 Zürich Wohnung 132 m 2 5.5 Zimmer CHF 3'450.– / Monat",
            ),
        ]:
            raw = f'<a href="{link}">{body}</a>'
            rows, _, _ = ex.agency(name, raw, scan.row, None)
            self.assertEqual(len(rows), 1, name)
            self.assertTrue(scan.matches(next(iter(rows.values()))))

    def test_statistics(self):
        stamp = "2026-12-29T10:00:00"
        feed = dict(
            updated=stamp,
            sources=[dict(name=n, note="Öffentliche Inserate") for n in ("a", "b")],
            items=[
                dict(url=n + key, flatId=key, source=n, seen=stamp)
                for n, key in [("a", "1"), ("a", "2"), ("b", "1")]
            ],
        )
        ex.statistics(
            feed, dict(sources=[dict(name="a", note="Keine freien Wohnungen gemeldet")])
        )
        self.assertEqual(
            [(s["hits"], s["exclusive"]) for s in feed["sources"]], [(2, 1), (1, 0)]
        )
        self.assertEqual(feed["sources"][0]["opened"], "2026-12-29")

    def test_project_push_once(self):
        def check(previous):
            feed = dict(
                sources=[], items=[], projects=[dict(key="id")], updated="2026-12-29"
            )
            ex.statistics(feed, previous)
            return feed

        feed = check({"projects": []})
        self.assertEqual(feed["projects"][0]["alertAt"], feed["updated"])
        self.assertNotIn("alertAt", check(feed)["projects"][0])
        self.assertNotIn(
            "alertAt", check({"knownProjects": ["id"], "projects": []})["projects"][0]
        )
