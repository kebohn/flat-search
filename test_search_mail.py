import tempfile
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock
from unittest import TestCase
from unittest.mock import patch

import search_mail as mail

URL = "https://www.newhome.ch/de/mieten/immobilien/wohnung/wohnung/ort-zuerich/5.5-zimmer/detail/1234567"
BODY = "Testweg 3, 8048 Zürich 5.5 Zimmer Wohnfläche 125 m² Miete CHF/Monat 3'900.–"


def email(text, sender="abo@newhome.ch", subtype="html"):
    return {"from": {"address": sender}, subtype: [text] if subtype == "html" else text}


def card(t=BODY, url=URL):
    return f'<div>{t}<a href="{url}?tracking=privat">Zum Inserat</a></div>'


class TestMail(TestCase):
    def test_public_fields(self):
        r = mail.parse_message(email(card()))
        self.assertEqual(list(r), [URL])
        self.assertEqual(r[URL]["Adresse"], "Testweg 3, 8048 Zürich")
        self.assertNotIn("privat", json.dumps(r))
        self.assertEqual(r[URL]["CHF"], 3900)

    def test_limits(self):
        for text in [
            BODY + " befristet",
            BODY.replace("125", "99"),
            BODY.replace("5.5", "4.5"),
            BODY.replace("3'900", "4'500"),
            BODY.replace("8048 Zürich", "8952 Schlieren"),
        ]:
            self.assertFalse(mail.parse_message(email(card(text))))
        self.assertFalse(
            mail.parse_message(email(card(), "abo@newhome.ch.example.org"))
        )
        self.assertFalse(
            mail.parse_message(email(card(url="https://www.newhome.ch/confirm/123")))
        )

    def test_cards_separate(self):
        other = URL.replace("1234567", "2234567")
        self.assertEqual(
            list(
                mail.parse_message(
                    email(
                        "<table><tr><td>"
                        + card()
                        + "</td><td>"
                        + card(BODY.replace("125", "52"), other)
                        + "</td></tr></table>"
                    )
                )
            ),
            [URL],
        )
        self.assertFalse(
            mail.parse_message(
                email(
                    "<div>"
                    + card("8048 Zürich 5 Zimmer")
                    + card("125 m² CHF 3000", other)
                    + "</div>"
                )
            )
        )

    def test_precedence(self):
        r = mail.parse_message(email(BODY + " " + URL, subtype="text"))
        self.assertIn(URL, r)
        results = [("Newhome", {URL: {"live": True}}, "ok", 1)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "alerts"
            path.write_text(json.dumps(r))
            mail.merge(results, path)
        self.assertTrue(results[0][1][URL]["live"])

    @patch("search_mail.time.sleep")
    @patch("search_mail.requests.Session")
    @patch("mail_setup.state", return_value={"id": "a" * 32, "domain": "example.org"})
    def test_read_only(self, state, session, sleep):
        client = session.return_value.__enter__.return_value
        client.headers = {}
        now = datetime.now(timezone.utc)

        def meta(i, hours):
            return {
                "id": str(i),
                "createdAt": (now - timedelta(hours=hours)).isoformat(),
                "from": {"address": "abo@newhome.ch"},
            }

        data = {
            "hydra:member": [
                meta(1, 3),
                meta(2, 36),
                {"from": {"address": "test@example.org"}},
            ],
            "hydra:totalItems": 3,
        }

        def resp(body):
            x = Mock(status_code=200)
            x.json.return_value = body
            return x

        client.request.side_effect = [
            resp({"token": "test"}),
            resp(data),
            resp(email(card())),
        ]
        self.assertIn(
            URL,
            mail.receive(
                json.dumps(
                    {"local": "radar" + "b" * 18, "password": "c" * 48, "id": "a" * 32}
                )
            ),
        )
        self.assertEqual(
            [c.args for c in client.request.call_args_list],
            [
                ("POST", "https://api.duckmail.sbs/token"),
                ("GET", "https://api.duckmail.sbs/messages?page=1"),
                ("GET", "https://api.duckmail.sbs/messages/1"),
            ],
        )
