from datetime import date
from unittest import TestCase
from unittest.mock import patch
from projects import window, parse, refresh, midpoint
from listing_info import details, district

NOW = date(2026, 12, 27)


class ProjectTests(TestCase):
    def test_window(self):
        self.assertFalse(window("Sommer 2026", NOW))
        self.assertTrue(window("Ende 2028", NOW))
        self.assertFalse(window("Januar 2029", NOW))
        self.assertTrue(window("Februar 2030", date(2028, 2, 29)))

    def test_stages(self):
        html = "Gebäude 1 Eigentümer A Baubeginn Mai 2025 Bauende/Bezug Sommer 2028 1- bis 6-Zimmer-Wohnungen Gebäude 2 Eigentümer B Bauende/Bezug 2027 4.5-Zimmer-Wohnungen Gebäude 3 Eigentümer C Bauende/Bezug 2030 5.5-Zimmer-Wohnungen"
        (one,) = parse("alt", html, NOW)
        self.assertEqual(one["name"], "Altwiesen · Gebäude 1")
        self.assertEqual(district(one["point"])["quartier"], "Hirzenbach")

    def test_discovery_city_and_size(self):
        html = """<article class="nb-karte" id="projekt-abc"><span class="nb-ort">Zürich-Seebach</span>
    <h3 class="nb-name">Neue Siedlung</h3><div class="nb-fakten">1.5–5.5 Zi. Bezug ab Sommer 2027</div></article>"""
        self.assertEqual(len(parse("wohn", html, NOW)), 1)
        self.assertFalse(
            parse("wohn", html.replace("Zürich-Seebach", "Winterthur"), NOW)
        )
        self.assertFalse(parse("wohn", html.replace("5.5 Zi", "4.5 Zi"), NOW))
        self.assertFalse(parse("wohn", html.replace("2027", "2031"), NOW))

    @patch("projects.fetch_group", return_value={})
    def test_stale(self, get):
        old = parse("letzi", "voraussichtlich ab Ende 2027 5.5 Zimmer", NOW)
        feed = dict(sources=[], items=[])
        refresh(feed, {"projects": old}, date(2026, 12, 29))
        self.assertTrue(feed["projects"][0]["stale"])
        self.assertFalse(feed["items"])
        refresh(feed, {"projects": old}, date(2027, 1, 10))
        self.assertFalse(feed["projects"])

    def test_tags(self):
        self.assertTrue(details("Neubauwohnung mit Terrasse")["newBuild"])
        self.assertNotIn("newBuild", details("Erstbezug nach Sanierung"))


class CatalogueTests(TestCase):
    def test_zh_discovery(self):
        import projects

        html = '<a href="/listing/mieten/zuerich/zuerich/beispiel/">Projekt<h3 class="card-title">Neubau in Zürich-Höngg</h3>2.5 / 5.5 Zi 8049 Zürich</a>'
        url, title, rooms = next(projects.project_links("nb", html))

        def entries(body):
            return projects.discover("nb", {url: (title, rooms, body)}, NOW)

        self.assertEqual(entries("Verfügbar ab: 1. Februar 2028")[0]["kreis"], 10)
        self.assertFalse(entries("Verfügbar ab: 1. April 2031"))
        self.assertFalse(entries("Sanierung Bezug ab Sommer 2027"))
        for old, new in [("5.5", "4.5"), ("8049 Zürich", "8400 Winterthur")]:
            self.assertFalse(list(projects.project_links("nb", html.replace(old, new))))
