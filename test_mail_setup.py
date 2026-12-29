import json, tempfile
from pathlib import Path
from urllib.error import HTTPError
from unittest import TestCase
from unittest.mock import patch
import mail_setup as setup


class SetupTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state.json"
        p = patch.object(setup, "STATE", self.state)
        p.start()
        self.addCleanup(p.stop)
        self.cfg = {"id": "a" * 32, "local": "radar" + "b" * 18, "password": "c" * 48}
        self.domains = {"hydra:member": [{"isVerified": True, "domain": "example.org"}]}
        self.address = self.cfg["local"] + "@example.org"

    @patch("mail_setup.api")
    def test_create_and_reuse(self, api):
        api.side_effect = [
            self.domains,
            {"address": self.address},
            {"token": "secret"},
            {"hydra:member": []},
            {"token": "secret"},
            {"hydra:member": []},
        ]
        self.assertTrue(setup.ensure(self.cfg))
        self.assertTrue(setup.ensure(self.cfg))
        self.assertEqual(
            json.loads(self.state.read_text()),
            {"id": "a" * 32, "domain": "example.org"},
        )
        self.assertEqual(
            [c.args[0] for c in api.call_args_list],
            [
                "domains?page=1",
                "accounts",
                "token",
                "messages?page=1",
                "token",
                "messages?page=1",
            ],
        )

    @patch("mail_setup.api")
    def test_no_domain(self, api):
        api.return_value = {
            "hydra:member": [
                {"isVerified": True, "ownerId": "owner", "domain": "example.org"}
            ]
        }
        self.assertFalse(setup.ensure(self.cfg))
        self.assertFalse(self.state.exists())

    @patch("mail_setup.api")
    def test_no_publish_before_auth(self, api):
        api.side_effect = [
            self.domains,
            HTTPError("", 422, "", {}, None),
            HTTPError("", 401, "", {}, None),
        ]
        with self.assertRaises(HTTPError):
            setup.ensure(self.cfg)
        self.assertFalse(self.state.exists())

    def test_wrong_id(self):
        with self.assertRaises(ValueError):
            setup.credentials(self.cfg, {"id": "d" * 32, "domain": "example.org"})
