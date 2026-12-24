"""The crawl rules, tested with a fake browser and a fake clock. Nothing touches the site."""

import gzip
from pathlib import Path

import pytest

from car_market.crawl import CrawlResult, Page, crawl

FIXTURES = Path(__file__).parent / "fixtures"
FIRST = 10000002
NOT_AN_AD = Page(200, b"<html><body>No existe</body></html>")


def ad(ad_id: int) -> Page:
    body = (FIXTURES / "ad_private.html").read_bytes()
    return Page(200, body.replace(b"10000002", str(ad_id).encode()))


class FakeSite:
    """Plays back one answer per request. None is a timeout."""

    def __init__(self, *answers: Page | None) -> None:
        self.answers = list(answers)
        self.asked: list[int] = []
        self.waits: list[float] = []

    def fetch(self, url: str) -> Page | None:
        self.asked.append(int(url.rpartition("=")[2]))
        return self.answers.pop(0)


def run(site: FakeSite, folder: Path, count: int) -> CrawlResult:
    return crawl(site.fetch, folder, start=FIRST, count=count, sleep=site.waits.append)


def test_saves_each_ad_and_waits_two_seconds_between_requests(tmp_path: Path) -> None:
    site = FakeSite(ad(FIRST), ad(FIRST + 1), ad(FIRST + 2))
    result = run(site, tmp_path, 3)
    assert (result.saved, result.missed, result.stopped) == (3, 0, None)
    assert site.asked == [FIRST, FIRST + 1, FIRST + 2]
    assert site.waits == [2, 2]
    saved = tmp_path / f"{FIRST}.html.gz"
    assert gzip.decompress(saved.read_bytes()) == ad(FIRST).body


def test_running_again_skips_saved_ads(tmp_path: Path) -> None:
    run(FakeSite(ad(FIRST)), tmp_path, 1)
    site = FakeSite(ad(FIRST + 1))
    result = run(site, tmp_path, 2)
    assert site.asked == [FIRST + 1]
    assert (result.saved, result.skipped) == (1, 1)


def test_a_403_stops_the_run_at_once(tmp_path: Path) -> None:
    site = FakeSite(ad(FIRST), Page(403, b"Forbidden"))
    result = run(site, tmp_path, 5)
    assert len(site.asked) == 2
    assert result.stopped is not None and "403" in result.stopped


def test_timeouts_429_and_5xx_back_off_and_retry_the_same_ad(tmp_path: Path) -> None:
    site = FakeSite(None, Page(429, b""), Page(503, b""), ad(FIRST), ad(FIRST + 1))
    result = run(site, tmp_path, 2)
    assert site.asked == [FIRST] * 4 + [FIRST + 1]
    assert site.waits == [10, 20, 40, 2]
    assert (result.saved, result.stopped) == (2, None)


def test_five_failures_in_a_row_stop_the_run(tmp_path: Path) -> None:
    site = FakeSite(*[None] * 5)
    result = run(site, tmp_path, 3)
    assert len(site.asked) == 5
    assert result.stopped is not None and "5 failures" in result.stopped


def test_a_page_that_is_not_the_ad_is_kept_apart_and_counted(tmp_path: Path) -> None:
    site = FakeSite(NOT_AN_AD, ad(999), Page(404, b"nope"), ad(FIRST + 3))
    result = run(site, tmp_path, 4)
    assert (result.saved, result.missed) == (1, 3)
    assert [p.name for p in tmp_path.glob("*.html.gz")] == [f"{FIRST + 3}.html.gz"]
    assert len(list((tmp_path / "not_ads").glob("*.html.gz"))) == 3


def test_a_hundred_misses_in_a_row_stop_the_run(tmp_path: Path) -> None:
    site = FakeSite(*[NOT_AN_AD] * 100)
    result = run(site, tmp_path, 500)
    assert len(site.asked) == 100
    assert result.stopped is not None and "100 misses" in result.stopped


def test_a_page_that_crashes_the_parser_is_still_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: bytes) -> None:
        raise RuntimeError("parser bug")

    monkeypatch.setattr("car_market.crawl.parse_ad", broken)
    with pytest.raises(RuntimeError):
        run(FakeSite(ad(FIRST)), tmp_path, 1)
    kept = tmp_path / "not_ads" / f"{FIRST}.html.gz"
    assert gzip.decompress(kept.read_bytes()) == ad(FIRST).body
