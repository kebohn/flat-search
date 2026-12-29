"""Run the user's one-time Newhome search registration. No address or page logs."""

import json
import os
import shutil
import sys
import time
import re
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright
import mail_setup

URL = "https://www.newhome.ch/de/suchabo/erstellen?livingAreaMin=120&location=1;2560&offerType=2&priceMax=4000&propertyType=2&roomsMin=5&roomsMax=8.5"


def register(address):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("google-chrome"),
            env={k: os.environ[k] for k in ("HOME", "PATH", "LANG") if k in os.environ},
        )
        try:
            page = browser.new_page(locale="de-CH")
            response = page.goto(URL, wait_until="domcontentloaded", timeout=40000)
            if not response or response.status != 200:
                print("Newhome Formular HTTP", response.status if response else 0)
                return False
            submit = page.get_by_role("button", name="Suchabo erstellen", exact=True)
            submit.wait_for(timeout=24000)
            if urlsplit(page.url).netloc != "www.newhome.ch" or parse_qs(
                urlsplit(page.url).query
            ) != parse_qs(urlsplit(URL).query):
                print("Abweichende Suchparameter. Abbruch.")
                return False
            body = page.locator("body").inner_text()
            if not all(
                term in body for term in ["Zürich", "kostenlos", "Mieten", "Wohnung"]
            ):
                print("Suchkriterien nicht bestätigt.")
                return False
            print("Kostenloses Zürcher Suchabo geladen.")
            consent = page.get_by_role(
                "button", name="Einstellungen verwalten", exact=True
            )
            if consent.is_visible():
                consent.click(timeout=6000)
                page.get_by_role("button", name="Nur Notwendiges", exact=True).click(
                    timeout=6000
                )
            field = page.locator("input[type=email]")
            if field.count() != 1:
                field = page.get_by_role("textbox", name=re.compile("E-Mail", re.I))
            field.fill(address, timeout=8000)
            if (
                field.input_value() != address
                or urlsplit(page.url).netloc != "www.newhome.ch"
            ):
                return False
            print("Adresse eingetragen.")
            submit.click(timeout=10000)
            print("Formular abgeschickt. Prüfe Posteingang.")
            page.wait_for_timeout(3500)
            return True
        finally:
            browser.close()


def check(login):
    token = mail_setup.api("token", login)["token"]
    items = mail_setup.api("messages?page=1", token=token)["hydra:member"]
    return [
        m
        for m in items
        if re.fullmatch(
            r"[^@\s]+@(?:[a-z0-9-]+\.)*newhome\.ch",
            m.get("from", {}).get("address", ""),
            re.I,
        )
    ]


def main():
    login = mail_setup.credentials(
        json.loads(os.environ.pop("RADAR_MAIL_TM")), mail_setup.state()
    )
    if check(login):
        print("Newhome-Nachricht bereits vorhanden. Kein erneuter Antrag.")
        return 0
    if not register(login["address"]):
        return 1
    for _ in range(5):
        time.sleep(8)
        if check(login):
            print("Newhome-Nachricht eingetroffen.")
            return 0
    print("Noch keine Newhome-Nachricht.")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("Suchabo nicht bestätigt.", type(e).__name__)
        sys.exit(1)
