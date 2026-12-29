"""Only a random setup ID and the provider's domain go into the public status."""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

STATE = Path("docs/mail-domain.json")
DOMAIN = r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(path, data=None):
    req = urllib.request.Request(
        "https://api.mail.tm/" + path,
        data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"} if data else {},
    )
    time.sleep(0.25)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=15) as response:
        return json.loads(response.read(250000))


def domains():
    result = api("domains?page=1")
    entries = (
        result
        if isinstance(result, list)
        else result.get("hydra:member", result.get("member", []))
    )
    return [
        x["domain"]
        for x in entries
        if x.get("isActive")
        and not x.get("isPrivate")
        and re.fullmatch(DOMAIN, x.get("domain", ""))
    ]


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def credentials(config, saved):
    if "address" in config:
        return {k: config[k] for k in ("address", "password")}
    if not re.fullmatch("[a-f0-9]{32}", config["id"]) or config["id"] != saved.get(
        "id"
    ):
        raise ValueError()
    if not re.fullmatch("radar[a-f0-9]{18}", config["local"]) or not re.fullmatch(
        "[a-f0-9]{48}", config["password"]
    ):
        raise ValueError()
    if not re.fullmatch(DOMAIN, saved["domain"]):
        raise ValueError()
    return {
        "address": config["local"] + "@" + saved["domain"],
        "password": config["password"],
    }


def ensure(config):
    saved = state()
    if "address" in config or saved.get("id") == config.get("id"):
        # Never rotate an existing address when authentication or the provider fails.
        login = credentials(config, saved)
        if not api("token", login).get("token"):
            raise ValueError()
        return True
    names = domains()
    if not names:
        return False
    new = {"id": config["id"], "domain": names[0]}
    login = credentials(config, new)
    try:
        created = api("accounts", login)
        if created.get("address") != login["address"]:
            raise ValueError()
    except urllib.error.HTTPError as exc:
        # A previous run may have created the account before the commit failed.
        if exc.code != 422:
            raise
    if not api("token", login).get("token"):
        raise ValueError()
    STATE.write_text(json.dumps(new) + "\n")
    return True


def main():
    try:
        secret = os.getenv("RADAR_MAIL_TM")
        if not secret:
            names = domains()
            print("Aktive öffentliche Domains:", len(names))
            print("Lauf ohne Zugangsdaten. Kein Konto erstellt.")
            return 0
        config = json.loads(secret)
        if "address" not in config:
            credentials(config, {"id": config["id"], "domain": "example.org"})
            print("Einrichtungsdaten geprüft.")

        if "--scheduled" in sys.argv and (
            "address" in config or state().get("id") == config.get("id")
        ):
            print("Postfach bereits eingerichtet.")
            return 0
        if not ensure(config):
            print(
                "::warning::Mail.tm hat derzeit keine öffentliche Domain. Einrichtung bleibt ausstehend."
            )
            return 0
        print("Postfach bereit. Anmeldung erfolgreich.")
        return 0
    except urllib.error.HTTPError as exc:
        print("Mail.tm antwortet mit HTTP", exc.code)
    except Exception:
        print("Einrichtung nicht bestätigt. Verbindung und Konfiguration prüfen.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
