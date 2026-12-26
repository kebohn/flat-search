from unittest import TestCase
from datetime import datetime, timezone
import scan, coops, publish


class Coops(TestCase):
    def extract(self, n, html):
        return coops.extract(n, html, scan.row)[0]

    def test_wohn(self):
        html = """<article class="card"><a href="/inserate/example"></a>
   <div class="card-location">Seeweg 2 8038 Zürich</div>
   <div class="card-metrics">5½ Zi. 126 m² CHF 3’620</div></article>"""
        rows = self.extract("Wohnschaft", html)
        self.assertTrue(scan.matches(next(iter(rows.values()))))
        self.assertFalse(
            self.extract("Wohnschaft", html.replace("8038 Zürich", "8400 Winterthur"))
        )
        self.assertFalse(
            self.extract("Wohnschaft", html.replace("/inserate/example", "/subscribe"))
        )

    def test_genos(self):
        html = """<div class="apt-card"><div class="apt-card__meta">Eventuell verfügbar 21/12/2026, 08:00</div><div class="apt-card__title">5 Zimmer · 8048 Zürich</div><div class="apt-facts">Miete 2000 Zimmer 5 Fläche 120</div></div>"""
        rows = self.extract("Genossenschaffen", html)
        self.assertTrue(scan.matches(next(iter(rows.values()))))
        self.assertFalse(
            self.extract(
                "Genossenschaffen", html.replace("Eventuell verfügbar", "Offline")
            )
        )

    def test_pwg(self):
        html = """<div class="liegenschaften-item hauptobjekt"><div class="row1"><div class="titel">5-Zimmerwohnung</div><div class="adresse">Seeweg 1 8038 Zürich</div>120 m² CHF 4000</div></div>"""
        self.assertEqual(len(self.extract("Stiftung PWG", html)), 1)
        self.assertFalse(
            self.extract("Stiftung PWG", html.replace("5-Zimmerwohnung", "Ladenfläche"))
        )

    def test_direct(self):
        html = '<ul class="block-freiemietobjekte__list"><li>5.5-Zimmerwohnung Seeweg 12, 8038 Zürich 128 m² CHF 3400</li></ul>'
        rows = self.extract("ABZ", html)
        items = publish.public(
            [("ABZ", rows, "OK", 1)], {}, datetime.now(timezone.utc)
        )["items"]
        self.assertEqual(items[0]["coop"], "ABZ")
        self.assertFalse(self.extract("ABZ", html.replace("128 m²", "")))
        self.assertFalse(
            scan.matches(
                next(
                    iter(
                        self.extract(
                            "ABZ", html.replace("Seeweg", "befristet Seeweg")
                        ).values()
                    )
                )
            )
        )

    def test_no_mix(self):
        self.assertFalse(
            self.extract(
                "FGZ",
                "<article>5-Zimmerwohnung 8038 Zürich CHF 4000</article><article>4-Zimmerwohnung 8048 Zürich 121 m²</article>",
            )
        )


class CityPages(TestCase):
    def test_public_notice_and_cards(self):
        from unittest.mock import Mock

        root = scan.sources["Stadt Zürich"]
        pages = {
            root: """<stzh-show hide-from-date="2027-01-08T12:00:00.000+01:00">Die nächsten Wohnungen schreiben wir am 8. Januar 2027 aus.</stzh-show>
          <stzh-card-navigation href="/de/lebenslagen/wohnen/freie-wohnungen/bestandeswohnungen.html"></stzh-card-navigation>""",
            root[:-5]
            + "/bestandeswohnungen.html": f"""<stzh-card-navigation href="/de/wohnungen/1.html">5.5-Zimmer-Wohnung Testweg 3, 8004 Zürich 125 m² CHF 3200</stzh-card-navigation>
          <stzh-cta href="{scan.CITY_LIST}"></stzh-cta>""",
        }
        client = Mock()
        client.get.return_value.headers = {"Location": "/login/rp/auth"}
        client.get.return_value.is_redirect = True
        _, rows, note, count = scan.city_pages(
            pages.__getitem__,
            0,
            client,
            datetime.fromisoformat("2026-12-27T12:00:00+01:00"),
        )
        self.assertEqual(count, 2)
        self.assertTrue(scan.matches(next(iter(rows.values()))))
        self.assertIn("8. Januar 2027", note)
        self.assertIn("Anmeldung", note)
        client.get.assert_called_once_with(
            scan.CITY_LIST, timeout=15, allow_redirects=False
        )
        _, _, note, _ = scan.city_pages(
            pages.__getitem__,
            0,
            client,
            datetime.fromisoformat("2027-01-09T12:00:00+01:00"),
        )
        self.assertNotIn("8. Januar", note)
