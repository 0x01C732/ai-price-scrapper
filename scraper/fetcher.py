"""Polite HTTP fetching: robots.txt check, a request delay, and a clear User-Agent."""

from __future__ import annotations

import time
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import UnicodeDammit

USER_AGENT = "AIPriceScraperDemo/1.0 (+educational demo)"


class Fetcher:
    def __init__(self, delay: float = 1.0, respect_robots: bool = True, timeout: float = 20.0):
        self.delay = delay
        self.respect_robots = respect_robots
        self._last_request = 0.0
        self._robots: dict[str, RobotFileParser | None] = {}
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            follow_redirects=True,
            timeout=timeout,
        )

    def _allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        origin = "{0.scheme}://{0.netloc}".format(urlparse(url))
        if origin not in self._robots:
            parser = RobotFileParser()
            try:
                resp = self.client.get(urljoin(origin, "/robots.txt"))
                if resp.status_code >= 400:
                    parser = None  # no robots.txt -> everything allowed
                else:
                    parser.parse(resp.text.splitlines())
            except httpx.HTTPError:
                parser = None
            self._robots[origin] = parser
        parser = self._robots[origin]
        return parser is None or parser.can_fetch(USER_AGENT, url)

    def get(self, url: str) -> str:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows fetching {url}")
        wait = self.delay - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        resp = self.client.get(url)
        self._last_request = time.monotonic()
        resp.raise_for_status()
        text = resp.text
        if "�" in text:
            # Server's declared charset is wrong (common: says UTF-8, sends Latin-1 "£").
            text = UnicodeDammit(resp.content, is_html=True).unicode_markup or text
        return text

    def close(self) -> None:
        self.client.close()
