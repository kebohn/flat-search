from unittest import TestCase
from unittest.mock import patch, Mock
from playwright.sync_api import TimeoutError as BrowserTimeout
import scan
import coops


class BrowserSources(TestCase):
    def test_zurlinden(self):
        def parse(cards):
            return coops.extract(
                "BG Zurlinden",
                '<section class="sec-freie-mietobjekte">'
                + cards
                + "</section><footer>8047 Zürich</footer>",
                scan.row,
            )

        other = "<figure><h3>Verkaufsflächen</h3>Horgen</figure><figure><h3>Parkplatz mieten</h3></figure>"
        rows, note = parse(other)
        self.assertFalse(rows)
        self.assertIn("2 Angebote", note)
        flat = "<figure><h3>5½ Zimmer Wohnung mit Garage</h3><p>Testweg 8, 8048 Zürich 130 m² CHF 3900</p></figure>"
        rows, note = parse(other + flat)
        self.assertTrue(scan.matches(next(iter(rows.values()))))
        self.assertFalse(parse(flat.replace("8048 Zürich", ""))[0])

    def test_newhome(self):
        link = "/de/mieten/immobilien/wohnung/wohnung/ort-zuerich/5.5-zimmer/detail/1234567"
        html = f"""<article><a href="{link}?location=1">5.5 Zimmer Wohnung Testweg 3, 8048 Zürich</a>
        <span>Miete CHF/Monat 3'910.–</span> Wohnfläche 125 m<sup>2</sup></article>"""
        rows = list(scan.parse("Newhome", scan.sources["Newhome"], html))
        self.assertEqual(len(rows), 1)
        self.assertTrue(scan.matches(rows[0]))
        self.assertEqual(rows[0]["CHF"], 3910)
        self.assertNotIn("?", rows[0]["Link"])

    @patch("scan.requests.Session")
    @patch("scan.ron_market")
    def test_browser_route(self, render, session):
        session.return_value.get.return_value = Mock(status_code=200, content=b"")
        render.side_effect = scan.RenderError("Browser · HTTP 403 · Cloudflare")
        _, rows, note, count = scan.scan("Newhome")
        self.assertTrue(render.called)
        self.assertFalse(rows)
        self.assertEqual(count, 0)
        self.assertIn("Cloudflare", note)

    def test_timeout(self):
        page = Mock()
        page.wait_for_function.side_effect = BrowserTimeout("time")
        with self.assertRaisesRegex(scan.RenderError, "nicht geladen"):
            scan.wait_for_offers(page, "BG Zurlinden")
