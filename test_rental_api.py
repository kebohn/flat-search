import os, unittest, json
from unittest.mock import patch, Mock
from datetime import datetime, timezone
import requests
import rental_api as api, scan, publish

SAMPLE = dict(
    id="4001234567",
    offer_type="rent",
    title="Wohnung",
    price=dict(currency="CHF", gross=4000, interval="MONTH"),
    rooms=5,
    living_space=120,
    address=dict(street="Testweg 3", postal_code="8004", locality="Zürich"),
)
COMP = dict(
    id=123,
    title="5½-Zimmerwohnung",
    address="Testweg 3, 8004 Zürich",
    key_facts=["5.5 Zimmer"],
    price=3900,
    area=123,
)


class RentalApi(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ, {"SCRAPPA_API_KEY": "fake-a", "APISH_KEY": "fake-b"}
        )
        env.start()
        self.addCleanup(env.stop)
        req = patch("rental_api.requests.get")
        self.get = req.start()
        self.addCleanup(req.stop)
        self.get.return_value.status_code = 200
        self.fallback = Mock(
            return_value=("Homegate", {}, "Unvollständig · HTTP 403", 0)
        )

    def run_portal(self, name="Homegate"):
        return api.collect(name, scan.row, 4000, self.fallback)

    def test_net_rent(self):
        for net in (3310, 4100, None):
            x = dict(SAMPLE, price=dict(SAMPLE["price"], net=net))
            row = api.listing("ImmoScout24", x, scan.row)
            self.assertEqual(row["CHF"], 4000)
            self.assertEqual(row.get("netRent"), 3310 if net == 3310 else None)

    def test_scrappa(self):
        self.get.return_value.json.return_value = {
            "success": True,
            "data": {"results": [SAMPLE], "pagination": {"has_more": True}},
        }
        for name in ("Homegate", "ImmoScout24"):
            result = self.run_portal(name)
            self.assertIn("weitere Seiten", result[2])
            args = self.get.call_args.kwargs
            self.assertEqual(args["params"]["min_area"], 120)
            self.assertEqual(args["params"]["max_price"], 4000)
            self.assertEqual(args["params"]["min_rooms"], 5)
            self.assertFalse(args["allow_redirects"])
            self.assertEqual(args["headers"]["x-api-key"], "fake-a")
            feed = publish.public([result], {}, datetime.now(timezone.utc))
            (item,) = feed["items"]
            self.assertTrue(item["url"].endswith("/mieten/4001234567"))
            self.assertNotIn("fake-a", json.dumps(feed))
        self.assertEqual(self.get.call_count, 4)
        self.fallback.assert_not_called()

    def test_comparis(self):
        self.get.return_value.json.return_value = {
            "listings": [COMP],
            "next_page": None,
        }
        result = self.run_portal("Comparis")
        (x,) = result[1].values()
        self.assertTrue(scan.matches(x))
        self.assertEqual(x["Zimmer"], 5.5)
        self.assertEqual(self.get.call_args.kwargs["headers"]["x-api-key"], "fake-b")
        self.assertIn("Brutto prüfen", x["Hinweise"])

    def test_filters(self):
        for changes in [
            dict(rooms=4.5),
            dict(living_space=119),
            dict(price={"gross": 4001}),
            dict(price={"gross": 3300, "currency": "EUR"}),
            dict(description="Befristet bis Ende Mai"),
            dict(is_temporary=True),
            dict(title="Einfamilienhaus"),
            dict(address="8400 Winterthur"),
            dict(address="8004 Zürich Flughafen"),
            dict(id="1?token=bad"),
        ]:
            with self.subTest(changes=changes):
                x = api.listing("Homegate", {**SAMPLE, **changes}, scan.row)
                self.assertFalse(x and scan.matches(x))

    def test_no_secret(self):
        os.environ["SCRAPPA_API_KEY"] = ""
        os.environ["GITHUB_ACTIONS"] = ""
        self.assertIn("kein Schlüssel", self.run_portal()[2])
        self.run_portal("Flatfox")
        self.get.assert_not_called()

    def test_failures(self):
        for code in (302, 401, 402, 429, 503):
            self.get.return_value.status_code = code
            self.assertIn(str(code), self.run_portal()[2])
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {"error": "fake-a"}
        self.assertIn("Antwortformat", self.run_portal()[2])
        self.get.side_effect = requests.Timeout("fake-a")
        self.assertNotIn("fake-a", self.run_portal()[2])
        self.assertEqual(self.get.call_count, 7)
        self.assertEqual(self.fallback.call_count, 7)

    def test_empty(self):
        self.get.return_value.json.return_value = {"data": {"results": []}}
        self.assertEqual(self.run_portal()[1], {})
        self.fallback.assert_not_called()

    def test_pages_and_management(self):
        pages = [
            {
                "listings": [dict(COMP, id=i, advertiser={"name": "Wincasa AG"})],
                "next_page": i + 1 if i < 3 else None,
            }
            for i in (1, 2, 3)
        ]
        self.get.return_value.json.side_effect = pages
        result = self.run_portal("Comparis")
        self.assertEqual(result[3], 3)
        self.assertEqual(
            [c.kwargs["params"]["page"] for c in self.get.call_args_list], [1, 2, 3]
        )
        feed = publish.public([result], {}, datetime.now(timezone.utc))
        self.assertEqual(len(feed["items"]), 3)
        self.assertIn("Wincasa", feed["items"][0]["providers"])

    def test_later_page_error_retains_rows(self):
        first = Mock(status_code=200)
        first.json.return_value = {
            "data": {"results": [SAMPLE], "pagination": {"has_more": True}}
        }
        self.get.side_effect = [first, Mock(status_code=429)]
        r = self.run_portal()
        self.assertEqual(len(r[1]), 1)
        self.assertIn("429", r[2])
        self.fallback.assert_not_called()
