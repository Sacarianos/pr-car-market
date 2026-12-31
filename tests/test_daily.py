"""The daily run, end to end, with a fake browser and clock. Nothing touches the site."""

import base64
import gzip
import subprocess
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from test_crawl import ad

from car_market import browser, cli, daily
from car_market.crawl import Page

NEWEST = 10_005_000
PAGES = Path("data/pages")
MISSING = Page(200, b"<html><span>Anuncio no disponible</span></html>")


class Site:
    """Has the ads in `ads` and nothing else. `answers` overrides single ids."""

    def __init__(self) -> None:
        self.ads: set[int] = set()
        self.answers: dict[int, Page | Exception | None] = {}
        self.asked: list[int] = []
        self.popups: list[str] = []

    def fetch(self, url: str) -> Page | None:
        ad_id = int(url.rpartition("=")[2])
        self.asked.append(ad_id)
        answer = self.answers.get(ad_id, ad(ad_id) if ad_id in self.ads else MISSING)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Site:
    """A site, and a folder where every id of the last day is saved up to NEWEST."""
    fake = Site()

    @contextmanager
    def open_browser() -> Generator[Callable[[str], Page | None]]:
        yield fake.fetch

    def notify(run: str, text: str) -> None:
        assert run == "daily run"
        fake.popups.append(text)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(daily, "IDS_A_DAY", 20)
    monkeypatch.setattr(browser, "open_browser", open_browser)
    monkeypatch.setattr(daily, "notify", notify)
    monkeypatch.setattr("time.sleep", lambda _: None)  # type: ignore[reportUnknownLambdaType]
    PAGES.mkdir(parents=True)
    for ad_id in range(NEWEST - daily.IDS_A_DAY, NEWEST + 1):
        save(ad_id)
    return fake


def save(ad_id: int) -> None:
    (PAGES / f"{ad_id}.html.gz").write_bytes(gzip.compress(ad(ad_id).body, compresslevel=1))


def saved(ad_id: int) -> bool:
    return (PAGES / f"{ad_id}.html.gz").exists()


def run(*options: str) -> int:
    return cli.main(["daily", "--live", *options])


def test_does_nothing_without_live(site: Site, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["daily"]) == 1
    assert "--live" in capsys.readouterr().err
    assert site.asked == []


def test_collects_after_the_newest_ad_and_ends_quietly(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    site.ads = {NEWEST + 1, NEWEST + 3}
    assert run() == 0
    # Then 100 misses in a row mean there are no more ads.
    assert site.asked == list(range(NEWEST + 1, NEWEST + 104))
    shown = capsys.readouterr().err
    assert "2 ads found, 0 of them recent gaps. 0 failed requests" in shown
    assert f"ads: {daily.IDS_A_DAY + 3} new, 0 changed, 0 unchanged. pages: 0 failed" in shown
    assert "stopped early" not in shown
    assert site.popups == []


def test_retries_the_gaps_of_the_last_day_only(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    filled, still_missing = NEWEST - daily.IDS_A_DAY, NEWEST - 5
    too_old = filled - 1
    for ad_id in (filled, still_missing):
        (PAGES / f"{ad_id}.html.gz").unlink()
    site.ads = {too_old, filled, NEWEST + 1}
    assert run() == 0
    assert site.asked[:3] == [filled, still_missing, NEWEST + 1]
    assert saved(filled)
    assert "2 ads found, 1 of them recent gaps" in capsys.readouterr().err


def test_missed_days_are_caught_up(site: Site) -> None:
    days = 3 * daily.IDS_A_DAY
    site.ads = set(range(NEWEST + 1, NEWEST + days, 7))
    assert run() == 0
    assert all(map(saved, site.ads))


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (Page(403, b""), f"the site answered 403 at ad {NEWEST + 2}"),
        (None, f"5 failures in a row at ad {NEWEST + 2}"),
        (
            RuntimeError("window closed\nlong log"),
            f"RuntimeError: window closed, at ad {NEWEST + 2}",
        ),
    ],
)
def test_an_early_stop_shows_why_and_still_loads(
    site: Site, answer: Page | Exception | None, reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    site.ads = {NEWEST + 1, NEWEST + 3}
    site.answers = {NEWEST + 2: answer}
    assert run() == 1
    assert site.popups == [f"stopped early: {reason}"]
    shown = capsys.readouterr().err
    assert f"stopped early: {reason}" in shown
    assert "1 ads found" in shown
    assert f"ads: {daily.IDS_A_DAY + 2} new" in shown
    assert not saved(NEWEST + 3)


@pytest.mark.parametrize("answer", [Page(302, b""), Page(200, b"<html>Un momento...</html>")])
@pytest.mark.parametrize("found", [0, 10])
def test_an_end_that_does_not_look_like_missing_ads_is_a_problem(
    site: Site, answer: Page, found: int
) -> None:
    """A block or a new page design partway through must not pass for the end of the ads."""
    site.ads = set(range(NEWEST + 1, NEWEST + 1 + found))
    site.answers = {NEWEST + found + ad_id: answer for ad_id in range(1, 101)}
    assert run() == 1
    assert site.popups == [
        f"100 of the last 100 pages, up to ad {NEWEST + found + 100}, are not the site's usual "
        "missing ad page: it may be blocking or have changed"
    ]


@pytest.mark.parametrize(("odd", "popups"), [(10, 0), (11, 1)])
def test_a_few_odd_pages_at_the_end_are_normal(site: Site, odd: int, popups: int) -> None:
    site.ads = {NEWEST + 1}
    site.answers = {NEWEST + 1 + ad_id: Page(200, b"odd") for ad_id in range(1, odd + 1)}
    assert run() == popups
    assert len(site.popups) == popups


def test_an_ad_that_always_fails_can_be_passed(site: Site) -> None:
    site.ads = {NEWEST + 1, NEWEST + 3}
    site.answers = {NEWEST + 2: Page(500, b"")}
    assert run() == 1
    assert run("--start", str(NEWEST + 3)) == 0
    assert saved(NEWEST + 3)


def test_a_browser_that_does_not_open_names_no_ad(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> None:
        raise RuntimeError("no display")

    monkeypatch.setattr(browser, "open_browser", broken)
    assert run() == 1
    assert site.popups == ["stopped early: RuntimeError: no display, before the first ad"]


def test_no_new_ads_is_a_warning(site: Site) -> None:
    assert run() == 1
    assert site.popups == [f"no new ads after ad {NEWEST}"]


def test_a_filled_gap_is_not_a_new_ad(site: Site, capsys: pytest.CaptureFixture[str]) -> None:
    gap = NEWEST - 5
    (PAGES / f"{gap}.html.gz").unlink()
    site.ads = {gap}
    assert run() == 1
    assert site.popups == [f"no new ads after ad {NEWEST}"]
    assert saved(gap)
    assert "1 ads found, 1 of them recent gaps" in capsys.readouterr().err


def test_a_run_that_never_reaches_the_end_says_so(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daily, "MOST_IDS", daily.IDS_A_DAY + 11)
    site.ads = set(range(NEWEST + 1, NEWEST + 50))
    assert run() == 1
    assert site.popups == [f"stopped early: more ads are left after ad {NEWEST + 10}. Run it again"]


def test_a_failed_load_shows_a_popup(site: Site) -> None:
    site.ads = {NEWEST + 1}
    Path("data/market.db").write_text("not a database, and long enough to be read as one" * 20)
    assert run() == 1
    assert site.popups == ["some saved ads did not load. See the terminal or data/update.log"]


def test_needs_a_saved_ad_to_start_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run() == 1
    assert "no saved ads in data/pages: run car-market scrape first" in capsys.readouterr().err


def test_a_popup_carries_its_text_as_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """An error message can hold quotes or code, and none of it may run in PowerShell."""
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    text = "it\u2019s '; Remove-Item x; <b>&"  # PowerShell reads \u2019 as a quote too.
    assert daily.notify("daily run", text) is None
    (command,) = commands
    assert command[0] == "powershell.exe"
    script = base64.b64decode(command[-1]).decode("utf-16-le")
    assert "Remove-Item" not in script
    assert "'Car market: daily run'" in script
    assert base64.b64encode(text.encode()).decode() in script


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (FileNotFoundError("powershell.exe"), "powershell.exe"),
        (subprocess.TimeoutExpired("powershell.exe", 30), "30 seconds"),
        (subprocess.CompletedProcess[str]([], 1, "", "notifications are off"), "are off"),
    ],
)
def test_a_popup_that_fails_says_why(
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception | subprocess.CompletedProcess[str],
    reason: str,
) -> None:
    def fake_run(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert reason in (daily.notify("daily run", "hello") or "")
