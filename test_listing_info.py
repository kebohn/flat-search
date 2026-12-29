from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
import shutil
import listing_info as info
import scan


class InfoTest(TestCase):
    def test_district(self):
        self.assertEqual(
            info.district(dict(lon=8.558337, lat=47.413567)),
            {"kreis": 11, "quartier": "Seebach"},
        )
        self.assertEqual(info.district(dict(lon=8.528816, lat=47.378925))["kreis"], 4)
        self.assertFalse(info.district(None))
        self.assertFalse(info.district(dict(lon=8, lat=47)))

    def test_text(self):
        self.assertEqual(
            info.details(
                "Tauschwohnung · Bezug ab 1. März 2027 · inseriert am 12.12.2026"
            ),
            dict(moveIn="2027-03-01", published="2026-12-12", swap=True),
        )
        for t in (
            "Keine Tauschwohnung",
            "Kein Wohnungstausch",
            "no swap",
            "Heizung wurde getauscht",
        ):
            self.assertFalse(info.swap(t))
        self.assertTrue(info.swap("Wohnung nur im Tausch"))
        self.assertFalse(scan.fixed_term("Unbefristet. Kein befristeter Vertrag."))
        self.assertTrue(scan.fixed_term("Miete bis zum 31.03.2027"))
        self.assertFalse(info.day("31.02.2027"))
        self.assertEqual(info.details("ab sofort")["moveIn"], "sofort")
        self.assertEqual(
            info.details(
                "",
                {
                    "available_from": "2027-06-01",
                    "published": "2026-11-01T12:30:00",
                    "is_swap": True,
                },
            ),
            dict(moveIn="2027-06-01", published="2026-11-01", swap=True),
        )

    def test_safety(self):
        for url in (
            "https://example.org/a",
            "https://media2.homegate.ch.evil.example/x",
            "http://localhost/a",
            123,
        ):
            self.assertFalse(info.safe_image(url))

    @patch("listing_info.read_picture", return_value="TAUSCHWOHNUNG · BEFRISTET")
    def test_ocr_flags_and_cache(self, ocr):
        f = {"items": [{"url": "a"}]}
        rows = [
            (
                "Home",
                {
                    "a": dict(
                        _images=["https://media2.homegate.ch/a.jpg"], moveIn="sofort"
                    )
                },
                "",
                1,
            )
        ]
        info.annotate(f, {}, rows, scan.fixed_term)
        self.assertEqual(
            list(f["items"][0]["pictureCheck"].values()),
            [["swap", "swapConfirmed", "temporary"]],
        )
        g = {"items": [{"url": "a"}]}
        info.annotate(g, f, rows, scan.fixed_term)
        self.assertEqual(f, g)
        ocr.assert_called_once()

    @patch("listing_info.requests.get")
    def test_real_text_recognition(self, get):
        if not shutil.which("tesseract"):
            self.skipTest("OCR optional")
        im = Image.new("RGB", (1000, 160), "white")
        ImageDraw.Draw(im).text(
            (40, 25),
            "TAUSCHWOHNUNG",
            font=ImageFont.load_default(size=78),
            fill="black",
        )
        buf = BytesIO()
        im.save(buf, format="PNG")
        resp = get.return_value.__enter__.return_value
        resp.status_code = 200
        resp.headers = {"Content-Type": "image/png"}
        resp.iter_content.return_value = [buf.getvalue()]
        self.assertTrue(
            info.swap(info.read_picture("https://media2.homegate.ch/a.png"))
        )


class SwapTest(TestCase):
    def test_request_only(self):
        text = "Wohnungstausch 5.5 Zi. Kreis 2 CHF 3500. Wir suchen ab 3 Zimmer in Zürich, max. Miete 4000 CHF. Idealerweise im Kreis 3/4/6/7."
        self.assertEqual(
            info.details(text)["swapWanted"],
            ["ab 3 Zi.", "bis CHF 4’000", "bevorzugt Kreis 3/4/6/7"],
        )
        for t in (
            "Wohnungstausch 5.5 Zi. Kreis 2",
            "Kein Tausch. Suche 3 Zimmer",
            "Tauschwohnung gesucht. Wir bieten 5 Zimmer in Zürich",
        ):
            self.assertNotIn("swapWanted", info.details(t))

    def test_discount(self):
        t = "Wohnungstausch. Ich suche eine Wohnung min. 1000.- günstiger als meine im K4. Zwischen 3-5 Zi."
        self.assertEqual(
            info.details(t)["swapWanted"],
            ["3–5 Zi.", "mind. CHF 1’000 günstiger", "Kreis 4"],
        )

    def test_share(self):
        d = info.details(
            "Flat-share swap. Looking for a minimum of 3 rooms in the city of Zürich."
        )
        self.assertTrue(d["swapShare"])
        self.assertEqual(d["swapWanted"], ["ab 3 Zi.", "Zürich"])

    def test_alternatives(self):
        d = info.details(
            "Ich suche 3½ oder grosse 2,5 Zimmer mit mindestens 80 m². Budget maximal ca. CHF 3'300.",
            {"is_swap": True},
        )
        self.assertEqual(
            d["swapWanted"],
            ["3.5 oder grosse 2.5 Zi.", "ab 80 m²", "bis ca. CHF 3’300"],
        )
        self.assertEqual(
            info.details("Tauschwohnung. 4½ Zimmer gesucht.")["swapWanted"], ["4.5 Zi."]
        )


class ComparisSwapTest(TestCase):
    cdn = "https://mapl-assets.b-cdn.net/immobilien/images/datacollect/"

    def test_metadata(self):
        for data in [
            {"agency": {"name": "Tauschwohnung GmbH"}},
            {"isSwapProperty": True},
            {"sources": ["Tauschwohnung"]},
        ]:
            self.assertTrue(info.enrich({"Quelle": "Comparis"}, data)["swap"])
        self.assertNotIn(
            "swap",
            info.enrich(
                {"Quelle": "Comparis"}, {"description": "Wir suchen etwas Kleineres."}
            ),
        )
        self.assertFalse(info.safe_image(self.cdn + "foo.jpg?redirect=evil"))
        self.assertFalse(
            info.safe_image(self.cdn.replace(".net/", ".net.example/") + "a.jpg")
        )
        self.assertFalse(info.swap_watermark(Image.new("RGB", (768, 576), "white")))

    @patch("listing_info.read_picture")
    def test_gallery(self, ocr):
        ocr.side_effect = lambda url: "Tauschwohnung" if "3.jpg" in url else ""
        data = dict(
            description="Daher suchen wir etwas Kleineres in ZH Höngg. Die Wohnung bietet 4 Zimmer.",
            imageUrls=[
                {"src": self.cdn + str(i) + ".jpg?width=768&quality=80"}
                for i in range(5)
            ],
        )
        row = info.enrich({"Quelle": "Comparis"}, data)
        feed = {"items": [{"url": "a"}]}
        info.annotate(feed, {}, [("Comparis", {"a": row}, "", 1)], scan.fixed_term)
        self.assertTrue(feed["items"][0]["swap"])
        self.assertEqual(feed["items"][0]["swapWanted"], ["Höngg"])
        self.assertEqual(ocr.call_count, 5)
