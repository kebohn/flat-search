import unittest
from datetime import datetime, timezone
import scan, coops, extra, publish


class NewSources(unittest.TestCase):
    def parse(self, name, html):
        return [r for r in scan.parse(name, scan.sources[name], html) if r]

    def test_immostreet(self):
        html = """<article class="results-item"><a class="link" href="https://www.homegate.ch/mieten/123?utm_source=abc"></a>
    <div class="location">Testweg 4, 8004 Zürich</div>
    <li class="item"><span class="key">Zimmer</span><span class="value">5½</span></li>
    <li class="item"><span class="key">Wohnfläche</span><span class="value">120 m²</span></li>
    <div class="price"><span class="amount">CHF 4’000</span></div></article>"""
        (r,) = self.parse("ImmoStreet", html)
        self.assertTrue(scan.matches(r))
        url = r["Link"]
        self.assertEqual(url, "https://www.homegate.ch/mieten/123")
        self.assertFalse(
            self.parse("ImmoStreet", html.replace("8004 Zürich", "8400 Winterthur"))
        )
        self.assertFalse(
            self.parse("ImmoStreet", html.replace("www.homegate.ch", "example.org"))
        )
        now = datetime.now(timezone.utc)
        results = [
            ("Home", {url: dict(r, Quelle="Home")}, "", 1),
            ("ImmoStreet", {url: r}, "", 1),
        ]
        data = publish.public(results, {}, now)
        (item,) = data["items"]
        self.assertEqual(item["providers"], ["Home", "ImmoStreet"])
        self.assertEqual([x["overlap"] for x in data["sources"]], [1, 1])
        results[0][1][url]["Hinweise"] = "Befristet"
        self.assertFalse(publish.public(results, data, now)["items"])

    def test_rentumo(self):
        h = '<a href="/inserate/5-zimmer-1"><p>Zürich</p>Testweg 5 5 Zimmer Wohnung 120 m² CHF 3.950</a>'
        self.assertTrue(scan.matches(self.parse("Rentumo", h)[0]))
        self.assertFalse(
            scan.matches(self.parse("Rentumo", h.replace("Testweg 5", ""))[0])
        )
        self.assertTrue(
            self.parse("Rentumo", h.replace("Testweg", "Wohnungstausch Testweg"))[0][
                "swap"
            ]
        )

    def test_rentola(self):
        h = '<div><a href="/listings/4-zimmer-wohnung"><p>5 Zimmer Wohnung von 125 m²</p><p>Testweg 5, 8004 Zürich</p><p>CHF 3900</p></a></div>'
        self.assertFalse(self.parse("Rentola", h))
        self.assertTrue(
            scan.matches(self.parse("Rentola", h.replace("4-zimmer", "5-zimmer"))[0])
        )

    def test_coop(self):
        h = '<div class="object">5-Zimmer-Wohnung Testweg 1, 8004 Zürich 120 m² CHF 4000</div>'
        rows, _ = coops.extract("BG Freiblick", h, scan.row)
        (r,) = rows.values()
        self.assertTrue(scan.matches(r))

    def test_pages(self):
        for name in extra.URLS:
            urls = extra.page_urls(name, True)
            self.assertEqual(len(set(urls)), len(urls))
            self.assertEqual(urls[0], scan.sources[name])


class MarketTests(unittest.TestCase):
    def test_swap_costs_and_wanted(self):
        html = """<article class="tw-ui-offer-list-item-card"><div class="tw-ui-offer-list-item-card-body"><a href="/expose/123">Grosszügig</a><span class="location">Zürich, Kreis 10</span>
        <li class="tw-ui-housing-core-value-item">CHF 3'500</li><li class="tw-ui-housing-core-value-item">145 m²</li><li class="tw-ui-housing-core-value-item">5,5 Zi.</li></div>
        <div class="tw-ui-offer-list-item-card-footer-search"><span class="location">in Zürich</span> ab 80 m² ab 4 Zimmer</div></article>"""
        detail = """<article><h2>Beschreibung</h2>Wohnung in Höngg</article><article><h2>Kosten</h2>Kaltmiete CHF 3'500 Nebenkosten CHF 300</article>"""

        def collect(body):
            return scan.markets(
                "Tauschwohnung", lambda u: html if u.endswith("zuerich") else body, 0
            )[1]

        (r,) = collect(detail).values()
        self.assertEqual((r["CHF"], r["Zimmer"], r["m2"]), (3800, 5.5, "145"))
        self.assertIn("ab 4 Zi.", r["swapWanted"])
        self.assertTrue(r["swap"])
        self.assertFalse(collect(detail.replace("300", "700")))
        self.assertFalse(collect(detail.replace(" in Höngg", " befristet")))
        self.assertFalse(collect(""))

    def test_tutti(self):
        from bs4 import BeautifulSoup

        s = BeautifulSoup(
            "<h1>5 Zimmer</h1>8004, Zürich Preis CHF 3'710.- pro Monat PLZ 8004 Zimmer 5.5 Fläche 143 Typ Mieten",
            "html.parser",
        )
        self.assertTrue(
            scan.matches(
                extra.tutti_detail("https://www.tutti.ch/de/vi/123", s, scan.row)
            )
        )

    def test_ron(self):
        html = """<div class="infinite-scroll-component"><div><a href="/market/posts/wohnung">5.5-Zimmer-Wohnung 138 m²</a> Biete CHF 3'500.00 8004 Zürich</div></div>"""

        def test(h):
            return [
                r
                for r in scan.parse("Ron Orp", scan.sources["Ron Orp"], h)
                if r and scan.matches(r)
            ]

        self.assertTrue(test(html))
        self.assertFalse(test(html.replace("Biete", "Suche")))
        self.assertFalse(test(html.replace("8004 Zürich", "8304 Wallisellen")))
