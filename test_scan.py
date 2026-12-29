import unittest, tempfile, json
from pathlib import Path
from unittest.mock import patch
import scan


class Tests(unittest.TestCase):
    def test_flatfox(self):
        x = dict(
            offer_type="RENT",
            object_category="APARTMENT",
            city="Zürich",
            public_address="8004 Zürich",
            url="/1",
            number_of_rooms=5.5,
            rent_gross=3800,
            description="befristet",
            surface_living=125,
        )
        rows = list(
            scan.parse(
                "Flatfox",
                scan.sources["Flatfox"],
                json.dumps(
                    dict(results=[x, dict(x, city="Uster"), dict(x, offer_type="SALE")])
                ),
            )
        )
        self.assertEqual(len(rows), 1)
        self.assertIn("Bedingungen", rows[0]["Hinweise"])

    def test_price(self):
        x = next(
            scan.parse(
                "Home",
                scan.sources["Home"],
                "<a href='/mieten/123456'><p>Weg 2</p>CHF 3’950 Month 5.5 rooms 124 m²</a>",
            )
        )
        self.assertEqual((x["CHF"], x["Zimmer"]), (3950, 5.5))
        self.assertIn("Brutto", x["Hinweise"])

    def test_archive(self):
        with tempfile.TemporaryDirectory() as d, patch("builtins.print"):
            out = Path(d)
            r = scan.row("Home", "https://example.org/1", "Weg 2", 5.5, 3950)
            result = [("Home", {r["Link"]: r}, "OK", 1)]
            scan.report(result * 2, out)
            with patch.object(scan, "now", "later"):
                scan.report(result, out)
            self.assertNotIn("**Neu**", (out / "README.md").read_text())
            self.assertEqual(len(json.loads((out / "archiv.json").read_text())), 1)
            scan.report([], out)
            self.assertNotIn("Weg 2", (out / "README.md").read_text())
            self.assertIn("Weg 2", (out / "archiv.json").read_text())


class PortalTests(unittest.TestCase):
    def parse(self, n, path, text):
        return list(scan.parse(n, scan.sources[n], f'<a href="{path}">{text}</a>'))

    def test_homegate(self):
        r = self.parse(
            "Homegate",
            "/mieten/123456?utm_source=abc",
            "1 / 8 CHF 3’390.– Premium 5.5 Zimmer 155m² Wohnfläche Wehrlisteig 19, 8049 Zürich",
        )[0]
        self.assertEqual(
            (r["Adresse"], r["Zimmer"], r["CHF"], r["m2"]),
            ("Wehrlisteig 19, 8049 Zürich", 5.5, 3390, "155"),
        )
        self.assertNotIn("?", r["Link"])

    def test_scout(self):
        r = self.parse(
            "ImmoScout24",
            "/mieten/123456",
            "5½ Zimmer, 170m², CHF 6'390.– Wieslergasse 8, 8049 Zürich",
        )[0]
        self.assertEqual(
            (r["Zimmer"], r["CHF"], r["Adresse"]),
            (5.5, 6390, "Wieslergasse 8, 8049 Zürich"),
        )

    def test_comparis(self):
        r = self.parse(
            "Comparis",
            "/immobilien/marktplatz/details/show/123456",
            "CHF 3'503 Mietpreis pro Monat Wohnung 5 Zimmer, 125 m²8050 Zürich Hagenholzstrasse 86 Grosse 5.5-Zimmer-Wohnung",
        )[0]
        self.assertEqual(r["Adresse"], "Hagenholzstrasse 86, 8050 Zürich")
        self.assertIn("widersprüchlich", r["Hinweise"])

    def test_other_cards(self):
        for n, path in [
            ("Immobilier", "/de/mieten/wohnung/zurich/zurich/wohnung-123456"),
            ("Newhome", "/de/mieten/wohnung/detail/1234566"),
            ("RealAdvisor", "/de/mieten/wohnung/abc"),
        ]:
            with self.subTest(n=n):
                self.assertEqual(
                    self.parse(n, path, "8001 Zürich 5,5 Zimmer CHF 3 900")[0]["CHF"],
                    3900,
                )

    def test_location_and_host(self):
        self.assertFalse(
            self.parse("Homegate", "/mieten/123", "5.5 Zimmer 8102 Oberengstringen")
        )
        self.assertFalse(
            self.parse(
                "Homegate", "https://example.org/mieten/123", "5.5 Zimmer 8001 Zürich"
            )
        )

    def test_import_on_denial(self):
        import os
        from email.message import EmailMessage

        with tempfile.TemporaryDirectory() as d, patch(
            "requests.Session.get"
        ) as get, patch("pathlib.Path.glob") as glob:
            get.return_value.status_code = 403
            f = Path(d) / "abo.eml"
            m = EmailMessage()
            m.set_content(
                '<a href="https://www.homegate.ch/mieten/123?token=secret">8001 Zürich 5.5 Zimmer CHF 3500</a>',
                subtype="html",
            )
            f.write_bytes(m.as_bytes())
            glob.return_value = [f]
            n, rows, status, count = scan.scan("Homegate")
            self.assertIn("403", status)
            self.assertEqual(list(rows), ["https://www.homegate.ch/mieten/123"])
            self.assertIn("Import", str(rows))


class PublicTests(unittest.TestCase):
    def test_limits(self):
        x = scan.row(
            "Home",
            "https://www.homegate.ch/mieten/1",
            "8004 Zürich",
            5,
            4000,
            area="120,0",
        )
        self.assertTrue(scan.matches(x))
        self.assertTrue(scan.matches(dict(x, Zimmer=6.5)))
        for change in [
            dict(Zimmer=4.5),
            dict(CHF=4000.5),
            dict(CHF=None),
            dict(m2=None),
            dict(m2=119.9),
            dict(Adresse="8302 Kloten"),
        ]:
            self.assertFalse(scan.matches(dict(x, **change)))

    def test_public_retention(self):
        import publish
        from datetime import datetime, timezone, timedelta

        at = datetime.now(timezone.utc)
        x = scan.row(
            "Home", "https://www.homegate.ch/mieten/1", "8004 Zürich", 5, 4000, area=120
        )

        def run(x, old={}):
            return publish.public([("Home", {x["Link"]: x}, "OK", 1)], old, at)

        feed = run(x)
        self.assertEqual(len(feed["items"]), 1)
        self.assertFalse(run(dict(x, CHF=4100), feed)["items"])
        self.assertFalse(run(dict(x, Hinweise="Import"))["items"])
        self.assertFalse(publish.public([], feed, at + timedelta(hours=49))["items"])
        self.assertTrue(publish.public([], feed, at + timedelta(hours=8))["items"])


class LeaseTests(unittest.TestCase):
    def test_fixed(self):
        for t in [
            "Befristet bis März 2027",
            "befristeter Vertrag",
            "Zwischenmiete",
            "MÖBLIERT, TEMPORÄR",
            "MIETDAUER ab 10. März 2027 bis 10. Juni 2027",
            "temporary flat",
            "zu vermieten bis Ende Mai",
        ]:
            self.assertTrue(scan.fixed_term(t), t)
            self.assertFalse(
                scan.matches(
                    scan.row(
                        "Home",
                        "https://www.homegate.ch/mieten/123",
                        "8004 Zürich",
                        5,
                        3750,
                        extra=t,
                        area=130,
                    )
                )
            )

    def test_open(self):
        for t in [
            "unbefristet",
            "nicht befristet",
            "keine Befristung",
            "Mindestmietdauer 12 Monate",
            "Bewerbung bis 1. März",
        ]:
            self.assertFalse(scan.fixed_term(t), t)


class TextLeaseTests(unittest.TestCase):
    def test_details(self):
        import publish
        from datetime import datetime, timezone

        url = "https://rentumo.ch/inserate/5-zimmer-123"

        def make():
            return {
                url: scan.row("Rentumo", url, "Testweg 1, Zürich", 5, 3900, area=125)
            }

        def page(text):
            return (
                '<script type="application/ld+json">'
                + json.dumps({"@type": "Apartment", "description": text})
                + "</script><p>Weitere Wohnung befristet</p>"
            )

        rows = make()
        scan.check_details(
            rows, lambda _: page("Befristete Zwischennutzung bis 30.06.2027"), 0
        )

        def run(rows, prev):
            return publish.public(
                [("Rentumo", rows, "", 1)], prev, datetime.now(timezone.utc)
            )

        f = run(rows, {})
        self.assertFalse(f["items"])
        rows = make()
        scan.check_details(rows, lambda _: "", 0)
        self.assertFalse(run(rows, f)["items"])
        rows = make()
        scan.check_details(
            rows, lambda _: page("Unbefristet, Mindestmietdauer 1 Jahr"), 0
        )
        self.assertTrue(run(rows, f)["items"])

    def test_terms(self):
        for t in (
            "Zwischennutzung",
            "Be- fristet",
            "Mietvertrag endet am 1. Mai 2027",
            "Verfügbar bis spätestens Ende April 2027",
            "limited until 31 May 2027",
            "Mietdauer 01.01.2027 – 01.02.2028",
        ):
            self.assertTrue(scan.fixed_term(t), t)
        for t in (
            "Keine Befristung",
            "Bewerbung bis Ende Mai",
            "Vermietung ab sofort. Besichtigung bis 1. Mai",
            "Mindestmietdauer 12 Monate",
            "Unbefristet ab Mai",
        ):
            self.assertFalse(scan.fixed_term(t) or scan.possible_term(t), t)
        self.assertTrue(scan.possible_term("Wohnen bis Ende Juli 2027"))

    def test_duplicate(self):
        import publish
        from datetime import datetime, timezone

        def entry(site, t):
            u = "https://www." + site.lower() + ".ch/mieten/4000000100"
            return (
                site,
                {
                    u: scan.row(
                        site, u, "Testweg 1, 8004 Zürich", 5, 3800, extra=t, area=120
                    )
                },
                "",
                1,
            )

        for term in ("Befristet", "Wohnen bis Ende März 2027"):
            feed = publish.public(
                [entry("Homegate", term), entry("ImmoScout24", "")],
                {},
                datetime.now(timezone.utc),
            )
            if term == "Befristet":
                self.assertFalse(feed["items"])
            else:
                self.assertTrue(all(i.get("leaseHint") for i in feed["items"]))


class FlatIdentity(unittest.TestCase):
    def group(self, *rows, previous=None, day="2026-12-01"):
        import publish

        stamp = day + "T12:00:00+00:00"
        base = dict(
            address="Teststr. 2, 8004 Zürich",
            rooms=5,
            area=120,
            price=3500,
            seen=stamp,
            first=stamp,
        )
        feed = dict(
            updated=stamp,
            items=[dict(base, source=url, url=url, **data) for url, data in rows],
        )
        publish.identify_flats(feed, previous or {})
        return feed

    def test_three_portals_then_later_repost(self):
        a = "https://www.homegate.ch/mieten/4001234567"
        b = a.replace("homegate", "immoscout24")
        f = self.group(
            (a, {}),
            (b, dict(address="8004 Zürich")),
            ("c", dict(address="Teststrasse 2")),
        )
        self.assertEqual(len({x["flatId"] for x in f["items"]}), 1)
        later = self.group(("d", {}), previous=f, day="2026-12-14")
        self.assertEqual(later["items"][0]["first"], f["updated"])
        self.assertEqual(later["items"][0]["flatId"], f["items"][0]["flatId"])
        expired = self.group(("d", {}), previous=f, day="2027-01-15")
        self.assertEqual(expired["items"][0]["first"], expired["updated"])

    def test_zip_conflicts_and_size(self):
        d = dict(published="2026-11-30")
        f = self.group(
            ("a", d),
            ("b", dict(d, address="8004 Zürich")),
            ("c", dict(area=119)),
            ("d", dict(rooms=4.5)),
        )
        self.assertEqual(len(f["items"]), 2)
        self.assertEqual(len({x["flatId"] for x in f["items"]}), 1)
        other = self.group(
            ("e", dict(d, address="Teststr. 4, 8004 Zürich")),
            previous=f,
            day="2026-12-02",
        )
        self.assertEqual(other["items"][0]["first"], other["updated"])
        f = self.group(
            ("a", d),
            ("b", dict(d, address="Teststr. 4, 8004 Zürich")),
            ("c", dict(d, address="8004 Zürich")),
        )
        self.assertEqual(len({x["flatId"] for x in f["items"]}), 3)

    def test_net_and_partial(self):
        f = self.group(
            ("a", dict(netRent=3200)),
            ("b", dict(price=3200, note="Brutto prüfen")),
            ("c", dict(area=130)),
        )
        self.assertEqual(len({x["flatId"] for x in f["items"]}), 2)
        self.assertFalse(self.group(("a", dict(swapShare=True)), ("b", {}))["items"])


class FullFlatfox(unittest.TestCase):
    @patch("scan.time.sleep")
    @patch("scan.requests.Session")
    def test_offsets(self, session, sleep):
        from unittest.mock import Mock

        def get(url, **kw):
            if url.endswith("robots.txt"):
                return Mock(status_code=200, content=b"User-agent: *\nAllow: /")
            x = dict(
                offer_type="RENT",
                object_category="APARTMENT",
                city="Zürich",
                public_address="8004 Zürich",
                url="/1",
                number_of_rooms=5.5,
                rent_gross=3550,
                surface_living=127,
            )
            return Mock(
                status_code=200,
                content=json.dumps(dict(results=[x] * 100, count=301)).encode(),
            )

        session.return_value.get.side_effect = get
        with patch.dict("os.environ", BACKFILL="1"):
            result = scan.scan("Flatfox")
        self.assertEqual(result[3], 4)
        self.assertEqual(len(result[1]), 1)
        self.assertEqual(
            [
                c.args[0].split("offset=")[1]
                for c in session.return_value.get.call_args_list
                if "offset=" in c.args[0]
            ],
            ["300", "200", "100"],
        )
