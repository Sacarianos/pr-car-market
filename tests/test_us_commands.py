import contextlib
import json
import threading
import time
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_clean import database
from us_fakes import listing

from car_market import cli, us_download
from car_market.us_download import Answer, web_get


def corollas(folder: Path) -> Path:
    ad = {
        "title": "Toyota Corolla LE",
        "year": 2023,
        "price": 24_000,
        "dealer_id": 7,
        "make_id": 49,
        "model_id": 717,
    }
    return database(folder, *[ad | {"mileage": 30_000 + i} for i in range(10)])


def api(url: str, headers: dict[str, str]) -> Answer:
    cars = [listing(vin=f"V{i}", miles=29_000 + 300 * i) for i in range(10)]
    body = json.dumps({"total": 10, "data": cars}).encode()
    return Answer(200, {"x-usage-remaining": "900"}, body)


def never(url: str, headers: dict[str, str]) -> Answer:
    raise AssertionError("asked without --live")


def test_without_live_nothing_is_asked_and_it_says_how_much_it_would(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "web_get", never)
    options = ["--db", str(corollas(tmp_path)), "--folder", str(tmp_path / "us")]

    assert cli.main(["us-prices", *options]) == 1

    assert "At most 2 calls" in capsys.readouterr().err
    assert not (tmp_path / "us").exists()


def test_download_then_compare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "web_get", api)
    monkeypatch.setattr(cli, "read_key", lambda: "secret-key")
    options = ["--db", str(corollas(tmp_path)), "--folder", str(tmp_path / "us")]

    assert cli.main(["us-prices", "--live", *options]) == 0
    assert cli.main(["us-gap", *options]) == 0

    shown = capsys.readouterr()
    assert "Toyota Corolla" in shown.out
    assert "+20%" in shown.out
    assert "secret-key" not in shown.out + shown.err


def test_compare_without_saved_us_ads_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    options = ["--db", str(corollas(tmp_path)), "--folder", str(tmp_path / "us")]

    assert cli.main(["us-gap", *options]) == 1

    assert "no US ads" in capsys.readouterr().err


class Redirects(BaseHTTPRequestHandler):
    asked: list[str]

    def do_GET(self) -> None:
        self.asked.append(self.path)
        self.send_response(302)
        self.send_header("Location", "/elsewhere")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def redirecting() -> Generator[tuple[str, list[str]]]:
    Redirects.asked = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Redirects)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/listings", Redirects.asked
    server.shutdown()
    server.server_close()


@pytest.mark.enable_socket
@pytest.mark.allow_hosts(["127.0.0.1"])
def test_a_redirect_is_never_followed_with_the_key(redirecting: tuple[str, list[str]]) -> None:
    address, asked = redirecting

    answer = web_get(address, {"Authorization": "Bearer secret-key"})

    assert answer.status == 302
    assert asked == ["/listings"]


def test_a_download_that_stopped_does_not_replace_the_last_whole_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "web_get", api)
    monkeypatch.setattr(cli, "read_key", lambda: "secret-key")
    options = ["--db", str(corollas(tmp_path)), "--folder", str(tmp_path / "us")]
    assert cli.main(["us-prices", "--live", *options]) == 0
    (tmp_path / "us" / "2099-01").mkdir()

    assert cli.main(["us-gap", *options]) == 0

    shown = capsys.readouterr()
    assert "Toyota Corolla" in shown.out
    assert "2099-01 did not finish" in shown.err


def test_a_refused_key_leaves_nothing_to_compare_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:

    def refuse(url: str, headers: dict[str, str]) -> Answer:
        return Answer(401, {}, b"")

    monkeypatch.setattr(cli, "web_get", refuse)
    monkeypatch.setattr(cli, "read_key", lambda: "secret-key")
    options = ["--db", str(corollas(tmp_path)), "--folder", str(tmp_path / "us")]

    assert cli.main(["us-prices", "--live", *options]) == 1
    assert cli.main(["us-gap", *options]) == 1

    assert "did not finish" in capsys.readouterr().err


class Trickles(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        with contextlib.suppress(OSError):
            for _ in range(100):
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(0.05)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.mark.enable_socket
@pytest.mark.allow_hosts(["127.0.0.1"])
def test_an_answer_that_trickles_in_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(us_download, "SECONDS_FOR_AN_ANSWER", 0.3)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Trickles)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    started = time.monotonic()

    answer = web_get(f"http://127.0.0.1:{server.server_port}/listings", {})

    assert answer.status == 0
    assert time.monotonic() - started < 2
    server.shutdown()
    server.server_close()


class CutsOff(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        self.wfile.write(b"half")

    def log_message(self, format: str, *args: object) -> None:
        pass


class SlowHeaders(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        with contextlib.suppress(OSError):
            for byte in b"HTTP/1.1 200 OK\r\nX-Slow: " + b"x" * 100:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.05)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.mark.enable_socket
@pytest.mark.allow_hosts(["127.0.0.1"])
@pytest.mark.parametrize("handler", [CutsOff, SlowHeaders])
def test_half_an_answer_or_slow_headers_are_no_answer(
    handler: type[BaseHTTPRequestHandler], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(us_download, "SECONDS_FOR_AN_ANSWER", 0.5)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    started = time.monotonic()

    answer = web_get(f"http://127.0.0.1:{server.server_port}/listings", {})

    assert answer.status == 0  # Which is tried again.
    assert time.monotonic() - started < 2
    server.shutdown()
    server.server_close()
