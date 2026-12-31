import json
import threading
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_clean import database
from us_fakes import listing

from car_market import cli
from car_market.us_download import Answer, web_get


def corollas(folder: Path) -> Path:
    ad = {
        "title": "Toyota Corolla LE",
        "year": 2023,
        "price": 24_000,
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
