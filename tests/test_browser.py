"""The real browser against a server on this computer. Nothing touches the site."""

import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast

import pytest

from car_market import browser
from car_market.browser import open_browser
from car_market.crawl import Page, crawl

pytestmark = [pytest.mark.enable_socket, pytest.mark.allow_hosts(["127.0.0.1"])]

SNEAKY = b"""<html><body><p>Hola</p><img src="/photo.jpg"><iframe src="/frame"></iframe>
<script>fetch("/fetch"); location.href = "/script";</script></body></html>"""
REFRESH = b'<html><head><meta http-equiv="refresh" content="0;url=/refresh"></head>Hola</html>'


class Site(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.asked: list[str] = []
        self.done = threading.Event()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.server_port}{path}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        site = cast(Site, self.server)
        site.asked.append(self.path)
        body = REFRESH if self.path.startswith("/meta") else SNEAKY
        self.send_response(403 if "403" in self.path else 200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.path.startswith("/stall"):
            self.wfile.write(body[:20])
            self.wfile.flush()
            site.done.wait(10)
            return
        self.wfile.write(body)


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.done.set()
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(("path", "body"), [("/ad", SNEAKY), ("/meta", REFRESH)])
def test_a_page_costs_one_request(site: Site, path: str, body: bytes) -> None:
    with open_browser(headless=True) as fetch:
        assert fetch(site.url(path)) == Page(200, body)
        time.sleep(0.5)
        assert fetch(site.url(f"{path}2")) == Page(200, body)
    assert site.asked == [path, f"{path}2"]


@pytest.mark.parametrize("path", ["/403?id=", "/meta403?id="])
def test_a_403_that_tries_to_navigate_still_stops_the_run(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr("car_market.crawl.AD_URL", site.url(path))
    with open_browser(headless=True) as fetch:
        result = crawl(fetch, tmp_path, start=1, count=5, sleep=lambda _: None)
    assert result.stopped == "the site answered 403 at ad 1"
    assert site.asked == [f"{path}1"]


def test_a_page_that_stalls_halfway_is_a_timeout(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser, "TIMEOUT_MS", 1000)
    threading.Timer(5, site.done.set).start()  # Ends the test even if the timeout is broken.
    with open_browser(headless=True) as fetch:
        started = time.monotonic()
        assert fetch(site.url("/stall")) is None
        assert time.monotonic() - started < 4
