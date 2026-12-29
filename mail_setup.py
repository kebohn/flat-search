"""Mail.tm provisioning. Never log response bodies or mailbox credentials."""

import json
import os
import re
import sys
import urllib.error
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(path, data=None, provider="mail.tm"):
    req = urllib.request.Request(
        "https://api." + provider + "/" + path,
        data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.build_opener(NoRedirect).open(req, timeout=18) as response:
        return json.loads(response.read(250000))


def domains(provider="mail.tm"):
    result = api("domains?page=1", provider=provider)
    if isinstance(result, dict):
        print("Format:", sorted(result.keys())[:12])
    entries = (
        result
        if isinstance(result, list)
        else result.get("hydra:member", result.get("member", []))
    )
    if "--setup" not in sys.argv:
        print("Domainliste:", len(entries), "Einträge")
        for x in entries[:2]:
            print(
                "Domainfelder:",
                sorted(x.keys()),
                "aktiv:",
                x.get("isActive"),
                "privat:",
                x.get("isPrivate"),
            )
    return [
        x["domain"]
        for x in entries
        if x.get("isActive")
        and not x.get("isPrivate")
        and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", x.get("domain", ""))
    ]


def ensure(config):
    login = {k: config[k] for k in ("address", "password")}
    try:
        token = api("token", login)
    except urllib.error.HTTPError as exc:
        if exc.code != 401 or config.get("create") is not True:
            raise
        user, domain = login["address"].split("@")
        if not re.fullmatch("radar[a-f0-9]{18}", user) or not re.fullmatch(
            "[a-f0-9]{48}", login["password"]
        ):
            raise ValueError()
        if domain not in domains():
            raise ValueError()
        created = api("accounts", login)
        if created["address"] != login["address"]:
            raise ValueError()
        token = api("token", login)
    if not token.get("token"):
        raise ValueError()


def main():
    try:
        if "--setup" not in sys.argv:
            available = False
            for provider in ("mail.tm", "mail.gw"):
                try:
                    names = domains(provider)
                    print(
                        provider, "Öffentliche Domain:", names[0] if names else "keine"
                    )
                    available = available or bool(names)
                except urllib.error.HTTPError as e:
                    print(provider, "HTTP", e.code)
                except Exception as e:
                    print(provider, type(e).__name__)
            return 0 if available else 1
        if not os.getenv("RADAR_MAIL_TM"):
            print("Bitte zuerst RADAR_MAIL_TM als Actions-Secret hinterlegen.")
            return 1
        ensure(json.loads(os.environ["RADAR_MAIL_TM"]))
        print("Postfach bereit. Anmeldung erfolgreich.")
        return 0
    except urllib.error.HTTPError as exc:
        print("Mail.tm antwortet mit HTTP", exc.code)
    except Exception:
        print("Einrichtung nicht bestätigt. Verbindung und Konfiguration prüfen.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
