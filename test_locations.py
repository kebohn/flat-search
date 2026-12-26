from unittest import TestCase
from unittest.mock import patch
from locations import keys, locate


class Locations(TestCase):
    def test_address(self):
        self.assertEqual(list(keys("Hagenholzstr. 94, 8050 Zürich")),
                         [("address", "hagenholzstrasse 94"), ("zipcode", "8050")])
        self.assertEqual(list(keys("8004 Zürich")), [("zipcode", "8004")])
        self.assertEqual(list(keys("Zürich")), [])

    @patch("locations.lookup")
    def test_cache(self, lookup):
        feed = {"items": [{"address": "Testweg 1"}, {"address": "Testweg 1, Zürich"}]}
        lookup.return_value = {"kind": "address", "lat": 47.38, "lon": 8.51}
        locate(feed, {})
        locate({"items": [{"address": "Testweg 1"}]}, feed)
        lookup.assert_called_once()
        self.assertEqual(feed["items"][1]["point"], lookup.return_value)

    @patch("locations.lookup")
    def test_fallback(self, lookup):
        feed = {"items": [{"address": "Testweg 2, 8004 Zürich"}]}
        lookup.side_effect = [TimeoutError(), {"kind": "zipcode", "lat": 47.38, "lon": 8.51}]
        locate(feed, {})
        self.assertEqual(feed["items"][0]["point"]["kind"], "zipcode")
