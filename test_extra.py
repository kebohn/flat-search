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
