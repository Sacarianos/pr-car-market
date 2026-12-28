"""The real browser against a server on this computer. Nothing touches the site."""

import gzip
import subprocess
import threading
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast

import pytest

from car_market import browser, daily
from car_market.browser import open_browser
from car_market.crawl import Page, crawl

pytestmark = [pytest.mark.enable_socket, pytest.mark.allow_hosts(["127.0.0.1"])]

# pytest-socket can't see into Chromium, so Chromium itself is told to find no other host.
ONLY_THIS_COMPUTER = ["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"]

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
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "/landed")
            self.end_headers()
            return
        self.send_response(403 if "403" in self.path else 200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.path.startswith("/drop"):
            self.wfile.write(body[:-10])
            return  # The connection closes before the whole body is sent.
        if "stall" in self.path:
            self.wfile.write(body[:-10] if "late" in self.path else body[:20])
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
    with open_browser(headless=True, args=ONLY_THIS_COMPUTER) as fetch:
        assert fetch(site.url(path)) == Page(200, body)
        time.sleep(0.5)
        assert fetch(site.url(f"{path}2")) == Page(200, body)
    assert site.asked == [path, f"{path}2"]


@pytest.mark.parametrize("path", ["/403?id=", "/meta403?id="])
def test_a_403_that_tries_to_navigate_still_stops_the_run(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr("car_market.crawl.AD_URL", site.url(path))
    with open_browser(headless=True, args=ONLY_THIS_COMPUTER) as fetch:
        result = crawl(fetch, tmp_path, start=1, count=5, sleep=lambda _: None)
    assert result.stopped == "the site answered 403 at ad 1"
    assert site.asked == [f"{path}1"]


def test_a_page_that_stalls_halfway_is_a_timeout(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser, "TIMEOUT_MS", 1000)
    threading.Timer(5, site.done.set).start()  # Ends the test even if the timeout is broken.
    with open_browser(headless=True, args=ONLY_THIS_COMPUTER) as fetch:
        started = time.monotonic()
        assert fetch(site.url("/stall")) is None
        assert time.monotonic() - started < 4


@pytest.mark.parametrize("path", ["/stall403?id=", "/latestall403?id=", "/drop403?id="])
def test_a_403_that_never_finishes_still_stops_the_run(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr(browser, "TIMEOUT_MS", 1000)
    monkeypatch.setattr("car_market.crawl.AD_URL", site.url(path))
    with open_browser(headless=True, args=ONLY_THIS_COMPUTER) as fetch:
        result = crawl(fetch, tmp_path, start=1, count=5, sleep=lambda _: None)
    assert result.stopped == "the site answered 403 at ad 1"
    assert site.asked == [f"{path}1"]


def test_a_redirect_is_a_miss_and_is_not_followed(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("car_market.crawl.AD_URL", site.url("/redirect?id="))
    with open_browser(headless=True, args=ONLY_THIS_COMPUTER) as fetch:
        result = crawl(fetch, tmp_path, start=1, count=2, sleep=lambda _: None)
    assert (result.missed, result.failed, result.stopped) == (2, 0, None)
    assert site.asked == ["/redirect?id=1", "/redirect?id=2"]


@pytest.mark.parametrize(
    ("close_at", "problem"),
    [
        (None, "100 of the last 100 pages, up to ad 1100, are not the site's usual"),
        (1005, "stopped early: TargetClosedError: "),
    ],
)
def test_the_daily_run_in_a_real_browser(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, close_at: int | None, problem: str
) -> None:
    """None of these pages is an ad, so it ends after 100 misses, or when the window closes."""
    monkeypatch.setattr("car_market.crawl.AD_URL", site.url("/ad?id="))
    monkeypatch.setattr(daily, "IDS_A_DAY", 0)
    (tmp_path / "1000.html.gz").write_bytes(gzip.compress(b"saved before"))
    marker = f"--this-test={site.server_port}"

    @contextmanager
    def opened() -> Generator[Callable[[str], Page | None]]:
        with open_browser(headless=True, args=[*ONLY_THIS_COMPUTER, marker]) as fetch:

            def closing(url: str) -> Page | None:
                if url.endswith(f"={close_at}"):
                    subprocess.run(["pkill", "-f", "--", marker], check=True)
                return fetch(url)

            yield closing

    result = daily.collect(opened, tmp_path, 1000, sleep=lambda _: None, log=lambda _: None)
    assert (result.found, result.failed) == (0, 0)
    assert (result.problem or "").startswith(problem)
    assert len(site.asked) == (4 if close_at else 100)
    if close_at:
        assert (result.problem or "").endswith("at ad 1005")


def test_these_tests_cannot_reach_another_host(site: Site) -> None:
    with open_browser(headless=True, args=ONLY_THIS_COMPUTER) as fetch:
        assert fetch(f"http://127.0.0.1.nip.io:{site.server_port}/ad") is None
        assert fetch(site.url("/ad")) == Page(200, SNEAKY)
    assert site.asked == ["/ad"]
