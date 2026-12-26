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
            list(f["items"][0]["pictureCheck"].values()), [["swap", "temporary"]]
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
