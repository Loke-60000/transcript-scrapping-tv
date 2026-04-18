"""Browser session management for Forever Dreaming."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright


FORUM_URL = "https://transcripts.foreverdreaming.org/viewforum.php?f=1662"


class BrowserSessionManager:
    def __init__(self, session_file: str | Path = "output/session/session.json") -> None:
        self.session_file = Path(session_file)

    def create_requests_session(self) -> requests.Session:
        data = json.loads(self.session_file.read_text(encoding="utf-8"))
        session = requests.Session()
        session.headers["User-Agent"] = data["user_agent"]
        for cookie in data["cookies"]:
            session.cookies.set(
                cookie["name"],
                cookie["value"],
                domain=cookie.get("domain"),
                path=cookie.get("path", "/"),
            )
        return session

    def refresh(self) -> Path:
        self.session_file.parent.mkdir(parents=True, exist_ok=True)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 800},
            )
            page = context.new_page()
            page.goto(FORUM_URL, wait_until="domcontentloaded", timeout=60_000)

            deadline = time.time() + 90
            while time.time() < deadline:
                try:
                    if page.query_selector("a.forumtitle, a.topictitle, div.forabg"):
                        break
                except Exception:
                    pass

                time.sleep(1)
                if "anubis" in page.url:
                    try:
                        page.wait_for_load_state("networkidle", timeout=5000)
                    except Exception:
                        pass
            else:
                print(f"[warn] still on {page.url} after 90s", file=sys.stderr)

            cookies = context.cookies()
            user_agent = page.evaluate("() => navigator.userAgent")
            self.session_file.write_text(
                json.dumps({"cookies": cookies, "user_agent": user_agent}, indent=2),
                encoding="utf-8",
            )
            print(f"[ok] wrote {len(cookies)} cookies, landed on {page.url}")
            browser.close()

        return self.session_file

    def is_valid(self) -> bool:
        if not self.session_file.exists():
            return False

        try:
            session = self.create_requests_session()
            response = session.get(FORUM_URL, timeout=30)
            response.raise_for_status()
        except Exception:
            return False

        soup = BeautifulSoup(response.text, "lxml")
        return bool(soup.select("a.forumtitle"))

    def ensure_valid(self, force_refresh: bool = False) -> requests.Session:
        if force_refresh or not self.is_valid():
            print("Refreshing browser session...", file=sys.stderr)
            self.refresh()

        if not self.is_valid():
            raise RuntimeError("Unable to create a valid browser session")

        return self.create_requests_session()
