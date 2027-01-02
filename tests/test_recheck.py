"""The recheck, end to end, with a fake browser and clock. Nothing touches the site."""

import gzip
import re
import sqlite3
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from test_store import PRIVATE
from test_store import save as save_at

from car_market import browser, cli, daily, recheck
from car_market.crawl import Page

PAGES = Path("data/pages")
RESULTS = (Path(__file__).parent / "fixtures" / "search.html").read_text()
TOP, _, REST = RESULTS.partition('<tr align="center" valign="middle">')
ROW = '<tr align="center" valign="middle">' + REST.split("<!-- end of ad -->")[0]
BLOCKED = Page(200, b"<html>Are you a robot?</html>")
FIRST = 10_000_010
PRICE = re.compile(r'<span class="Tahoma14BrownNound">.*?</span>')


def ad_body(ad_id: int, price: str = "$7,900", make: int = 49, year: int = 2016) -> bytes:
    body = PRIVATE.replace(b"10000002", str(ad_id).encode()).replace(b"$7,900", price.encode())
    link = f"Marca={make}&amp;Modelo=1&amp;FromYear={year}&amp;ToYear={year}"
    pattern = rb"(UDTListMarcaModeloY\.asp\?)[^\"]*"
    return re.sub(pattern, lambda found: found[1] + link.encode(), body)


class Site:
    """Lists the ads in `ads` as (price, make, year), and opens them."""

    def __init__(self) -> None:
        self.ads: dict[int, tuple[str, int, int]] = {}
        self.unlisted: set[int] = set()
        self.repeated: int | None = None  # Listed again, in the place of the next ad.
        self.answers: dict[str, Page | Exception | None] = {}  # By a part of the address.
        self.asked: list[str] = []
        self.popups: list[str] = []
        self.waits: list[float] = []

    def fetch(self, url: str) -> Page | None:
        self.asked.append(url)
        for part, answer in self.answers.items():
            if part in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        query = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        if "AutoNumAnuncio" in query:
            ad_id = int(query["AutoNumAnuncio"])
            if ad_id not in self.ads:
                call = f"<script>AddDataLog(1, {ad_id}, 0, 2, 4);</script>"
                return Page(200, call.encode() + b"<span>Anuncio no disponible</span>")
            return Page(200, ad_body(ad_id, *self.ads[ad_id]))
        return self.results(query)

    def results(self, query: dict[str, str]) -> Page:
        make, low, high, offset = (
            int(query[name]) for name in ("Marca", "FromYear", "ToYear", "offset")
        )
        found = [
            (ad_id, price)
            for ad_id, (price, ad_make, year) in self.ads.items()
            if ad_make == make and low <= year <= high and ad_id not in self.unlisted
        ][: recheck.LIMIT]
        shown = found[offset : offset + recheck.ADS_A_PAGE]
        for at, (ad_id, _) in enumerate(shown[:-1]):
            if ad_id == self.repeated:
                shown[at + 1] = shown[at]
        rows = "".join(
            (ROW.replace("$17,995", price) if price else PRICE.sub("", ROW)).replace(
                "10000001", str(ad_id)
            )
            for ad_id, price in shown
        )
        first = offset + 1 if found else 0
        count = f"{first} al {offset + len(shown)} de {len(found)}"
        return Page(200, (TOP.replace("1 al 3 de 3", count) + rows + "</table>").encode())

    @property
    def opened(self) -> list[int]:
        return [int(url.rpartition("=")[2]) for url in self.asked if "AutoNumAnuncio" in url]

    @property
    def searched(self) -> list[tuple[int, int, int, int]]:
        found: list[tuple[int, int, int, int]] = []
        for url in self.asked:
            query = parse_qs(urlsplit(url).query)
            if "Marca" in query:
                names = ("Marca", "FromYear", "ToYear", "offset")
                make, low, high, offset = (int(query[name][0]) for name in names)
                found.append((make, low, high, offset))
        return found


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Site:
    """A site with three ads, all saved and loaded a month ago."""
    fake = Site()

    @contextmanager
    def open_browser() -> Generator[Callable[[str], Page | None]]:
        yield fake.fetch

    def notify(run: str, text: str) -> None:
        assert run == "recheck"
        fake.popups.append(text)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(browser, "open_browser", open_browser)
    monkeypatch.setattr(daily, "notify", notify)
    monkeypatch.setattr("time.sleep", fake.waits.append)
    for ad_id in (FIRST, FIRST + 1, FIRST + 2):
        fake.ads[ad_id] = ("$7,900", 49, 2016)
        have(ad_id)
    assert cli.main(["load"]) == 0
    return fake


def have(ad_id: int, *, days_ago: int = 30, folder: str = "", **ad: Any) -> None:
    saved_at = int((datetime.now(UTC) - timedelta(days=days_ago)).timestamp())
    save_at(PAGES / folder, ad_id, ad_body(ad_id, **ad), saved_at)


def run(*options: str) -> int:
    return cli.main(["recheck", "--live", *options])


def rows(query: str) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect("data/market.db")) as connection:
        return connection.execute(query).fetchall()


def test_does_nothing_without_live(site: Site, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["recheck"]) == 1
    assert "nothing requested" in capsys.readouterr().err
    assert site.asked == []


def test_a_market_that_did_not_change_costs_only_the_results(site: Site) -> None:
    assert run() == 0
    assert site.opened == []
    assert site.searched == [(49, 0, datetime.now(UTC).year + 1, 0)]
    assert site.popups == []


def test_a_new_price_is_opened_and_kept_next_to_the_old_one(site: Site) -> None:
    site.ads[FIRST] = ("$7,500", 49, 2016)
    assert run() == 0
    assert site.opened == [FIRST]
    assert rows(f"SELECT price FROM price_history WHERE ad_id = {FIRST} ORDER BY seen_at") == [
        (7900,),
        (7500,),
    ]
    assert b"$7,900" in gzip.decompress((PAGES / f"{FIRST}.html.gz").read_bytes())
    assert run() == 0
    assert site.opened == [FIRST]


def test_a_missing_ad_is_gone_only_when_its_own_page_says_so(site: Site) -> None:
    del site.ads[FIRST]
    site.unlisted.add(FIRST + 1)
    assert run() == 0
    assert site.opened == [FIRST, FIRST + 1]
    assert rows("SELECT ad_id, back_at FROM gone") == [(FIRST, None)]


def test_a_missing_ad_is_opened_again_after_5_days(site: Site) -> None:
    site.unlisted |= {FIRST, FIRST + 1}
    have(FIRST, days_ago=6, folder="rechecks/a")
    have(FIRST + 1, days_ago=4, folder="rechecks/a")
    assert cli.main(["load"]) == 0
    assert run() == 0
    assert site.opened == [FIRST]


def test_a_gone_ad_is_left_alone_until_it_is_listed_again(site: Site) -> None:
    gone = site.ads.pop(FIRST)
    assert run() == 0
    assert run() == 0
    assert site.opened == [FIRST]
    with closing(sqlite3.connect("data/market.db")) as connection, connection:
        connection.execute("UPDATE gone SET gone_at = '2026-01-01T00:00:00Z'")
        connection.execute("UPDATE pages SET saved_at = '2026-01-01T00:00:00Z' WHERE rowid = 4")
    site.ads[FIRST] = gone
    assert run() == 0
    assert site.opened == [FIRST, FIRST]
    assert rows("SELECT back_at IS NOT NULL FROM gone") == [(1,)]


def test_older_ads_are_saved_newest_first_up_to_the_limit(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    for ad_id in (FIRST - 5, FIRST - 3, FIRST - 4):
        site.ads[ad_id] = ("$5,000", 49, 2016)
    assert run("--old-ads", "2") == 0
    assert site.opened == [FIRST - 3, FIRST - 4]
    assert (PAGES / f"{FIRST - 3}.html.gz").exists()
    assert "2 older ads saved, 1 left" in capsys.readouterr().err
    assert run("--old-ads", "2") == 0
    assert site.opened == [FIRST - 3, FIRST - 4, FIRST - 5]


def test_ads_newer_than_the_last_daily_run_are_left_to_it(site: Site) -> None:
    """The daily run starts from the newest saved ad, so saving one here would skip the rest."""
    site.ads[FIRST + 50] = ("$5,000", 49, 2016)
    assert run() == 0
    assert site.opened == []
    assert daily.newest_ad(PAGES) == FIRST + 2


def test_changed_and_missing_ads_come_before_older_ones(site: Site) -> None:
    site.ads[FIRST - 1] = ("$5,000", 49, 2016)
    site.ads[FIRST + 2] = ("$1,000", 49, 2016)
    del site.ads[FIRST]
    assert run() == 0
    assert site.opened == [FIRST + 2, FIRST, FIRST - 1]


def test_every_page_of_the_results_is_read(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recheck, "ADS_A_PAGE", 2)
    assert run() == 0
    assert [offset for *_, offset in site.searched] == [0, 2]
    assert len(list(Path("data/searches").rglob("*.html.gz"))) == 2


def test_a_make_over_the_limit_is_split_by_year(
    site: Site, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(recheck, "LIMIT", 4)
    for number, year in enumerate([1990, 2005, 2010, 2018, 2020, 2022]):
        have(FIRST + 10 + number, year=year)
        site.ads[FIRST + 10 + number] = ("$7,900", 49, year)
    assert cli.main(["load"]) == 0
    assert run() == 0
    # Every ad was found and every page read, or an ad would be opened as missing.
    assert site.opened == []
    assert "0 results pages could not be read" in capsys.readouterr().err
    ranges = [(low, high) for _, low, high, _ in site.searched]
    assert ranges[0] == (0, datetime.now(UTC).year + 1)
    assert len(ranges) > 2


def test_too_many_ads_in_one_year_skips_only_that_and_says_so(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recheck, "LIMIT", 3)
    have(FIRST + 3, make=60)
    have(FIRST + 4, year=2010)
    have(FIRST + 5, year=2010)
    site.ads[FIRST + 5] = ("$7,900", 49, 2010)
    assert cli.main(["load"]) == 0
    site.ads[FIRST + 3] = ("$7,500", 60, 2016)
    del site.ads[FIRST]
    site.ads[FIRST - 1] = ("$7,900", 49, 2016)
    assert run() == 1
    assert "Toyota 2016 is over the site's limit of 3 ads" in site.popups[0]
    # The next make is still checked, and so are the other years of the first one. An ad from
    # the full year may just not be shown, so it doesn't count as missing.
    assert site.opened == [FIRST + 4, FIRST + 3, FIRST - 1]
    assert rows("SELECT ad_id FROM gone") == [(FIRST + 4,)]


def test_a_page_that_repeats_the_first_one_is_not_trusted(
    site: Site, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(recheck, "ADS_A_PAGE", 2)
    have(FIRST + 3)
    assert cli.main(["load"]) == 0
    query = {"Marca": "49", "FromYear": "0", "ToYear": "3000", "offset": "0"}
    site.answers["offset=2"] = site.results(query)
    assert run() == 1
    assert site.opened == []  # Not every page was read, so nothing counts as missing.
    printed = capsys.readouterr().err
    assert "starts at ad 1 instead of 3" in printed
    assert "Toyota: 2 listed, 0 to open for their price, not fully read" in printed


def test_a_403_stops_at_once_and_shows_a_popup(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    site.answers["Marca"] = Page(403, b"")
    assert run() == 1
    assert len(site.asked) == 1
    assert "403" in site.popups[0]
    assert "older ads not counted" in capsys.readouterr().err


def test_results_that_cannot_be_read_stop_the_run(site: Site) -> None:
    for make in range(60, 66):
        for number in range(recheck.MOST_TO_PROVE_EMPTY + 1):
            have(FIRST + make * 100 + number, make=make)
    assert cli.main(["load"]) == 0
    site.answers["Marca"] = BLOCKED
    assert run() == 1
    # The first make has only three ads, and all of them open, so it isn't a sign of a block.
    assert [make for make, *_ in site.searched] == [49, 60, 61, 62, 63, 64]
    assert "can't be read" in site.popups[0]
    assert rows("SELECT * FROM gone") == []


def test_one_make_that_cannot_be_read_does_not_stop_the_rest(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    have(FIRST + 3, make=60)
    have(FIRST + 4, make=60)
    site.ads[FIRST + 4] = ("$7,900", 60, 2016)
    assert cli.main(["load"]) == 0
    site.answers["Marca=49"] = BLOCKED
    assert run() == 1
    assert site.opened == [FIRST, FIRST + 1, FIRST + 2, FIRST + 3]
    assert "1 results pages could not be read" in capsys.readouterr().err
    assert site.popups == ["1 results pages could not be read. See the terminal or data/update.log"]


def test_makes_with_every_ad_sold_do_not_stop_the_run(site: Site) -> None:
    """Their search has no ads, which by itself looks like a page we can't read."""
    for make in range(1, 9):
        have(FIRST + 10 + make, make=make)
    assert cli.main(["load"]) == 0
    site.ads[FIRST] = ("$7,500", 49, 2016)
    for _ in range(2):  # The second time, every ad of those makes is known to be gone.
        assert run() == 0
        assert site.opened == [*range(FIRST + 11, FIRST + 19), FIRST]
    assert rows("SELECT count(*) FROM gone") == [(8,)]
    assert site.popups == []


def test_ads_that_are_up_but_not_listed_do_not_stop_the_run(site: Site) -> None:
    for make in range(1, 9):
        have(FIRST + 10 + make, make=make)
        site.ads[FIRST + 10 + make] = ("$7,900", make, 2016)
        site.unlisted.add(FIRST + 10 + make)
    assert cli.main(["load"]) == 0
    site.ads[FIRST] = ("$7,500", 49, 2016)
    for _ in range(2):  # The second time, those ads were opened lately. Each is still a check.
        assert run() == 0
        assert site.popups == []
    small = range(FIRST + 11, FIRST + 19)
    assert site.opened == [*small, FIRST, *small]


def test_a_search_goes_on_after_a_repeated_ad_and_a_page_without_prices(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first automatic update stopped there in 30 searches, and sent no prices."""
    monkeypatch.setattr(recheck, "ADS_A_PAGE", 6)
    for number in range(3, 18):
        have(FIRST + number)
        # The second page has no prices, and the third one has the ad that changed.
        site.ads[FIRST + number] = ("" if 6 <= number < 12 else "$7,900", 49, 2016)
    assert cli.main(["load"]) == 0
    site.ads[FIRST + 17] = ("$7,500", 49, 2016)
    site.repeated = FIRST + 1
    assert run() == 0
    assert [offset for *_, offset in site.searched] == [0, 6, 12]
    assert FIRST + 17 in site.opened
    assert site.popups == []


def test_a_make_that_shrinks_while_it_is_read_is_still_read_whole(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recheck, "ADS_A_PAGE", 2)
    ask = site.results

    def removed_after_the_first_page(query: dict[str, str]) -> Page:
        answer = ask(query)
        site.ads.pop(FIRST + 2, None)
        return answer

    monkeypatch.setattr(site, "results", removed_after_the_first_page)
    assert run() == 0
    assert [offset for *_, offset in site.searched] == [0, 2, 0]
    assert site.opened == [FIRST + 2]
    assert len(list(Path("data/searches").rglob("*.html.gz"))) == 3


def test_older_ads_we_cannot_read_do_not_block_the_rest(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    older = [FIRST - 1 - number for number in range(60)]
    unreadable = older[::4]
    for ad_id in older:
        site.ads[ad_id] = ("$5,000", 49, 2016)
    for ad_id in unreadable:
        site.answers[f"AutoNumAnuncio={ad_id}"] = BLOCKED
    assert run("--old-ads", "30") == 0
    assert run("--old-ads", "30") == 0
    readable = [ad_id for ad_id in older if ad_id not in unreadable]
    assert all((PAGES / f"{ad_id}.html.gz").exists() for ad_id in readable)
    capsys.readouterr()
    before = len(site.opened)
    for _ in range(3):  # Only the unreadable ones are left: a few a run, in turns.
        assert run() == 0
    tried = site.opened[before:]
    assert len(tried) == 3 * recheck.MOST_TO_TRY_AGAIN
    assert set(tried) == set(unreadable)
    assert "15 of them could not be read before" in capsys.readouterr().err


def test_older_ads_that_were_only_not_available_are_filled_in(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    """The daily run can ask for an id before its ad is up. That page is not a failure."""
    early = [FIRST - 1 - number for number in range(recheck.MOST_TO_TRY_AGAIN + 3)]
    for ad_id in early:
        removed = site.fetch(f"?AutoNumAnuncio={ad_id}")
        assert removed is not None
        save_at(PAGES / "not_ads", ad_id, removed.body, 1_760_000_000)
    never_asked, bad = FIRST - 50, FIRST - 51
    save_at(PAGES / "not_ads", bad, BLOCKED.body, 1_760_000_000)
    for ad_id in (*early, never_asked, bad):
        site.ads[ad_id] = ("$5,000", 49, 2016)
    site.asked.clear()
    assert run() == 0
    assert site.opened == [never_asked, *early, bad]
    assert "1 of them could not be read before" in capsys.readouterr().err


def test_an_empty_search_is_not_believed_when_we_have_many_ads(site: Site) -> None:
    for number in range(recheck.MOST_TO_PROVE_EMPTY + 1):
        have(FIRST + 10 + number, make=60)
    assert cli.main(["load"]) == 0
    assert run() == 1
    assert site.opened == []


def test_a_price_that_keeps_differing_is_not_opened_every_time(site: Site) -> None:
    site.ads[FIRST] = ("$7,500", 49, 2016)
    site.answers[f"AutoNumAnuncio={FIRST}"] = Page(200, ad_body(FIRST))
    assert run() == 0
    assert run() == 0
    assert site.opened == [FIRST]


def test_a_price_in_the_results_we_cannot_read_is_named(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    site.ads[FIRST] = ("$7.900", 49, 2016)
    assert run() == 0
    assert f"ad {FIRST}: price not understood: $7.900" in capsys.readouterr().err


@pytest.mark.parametrize("number", ["-1", "many"])
def test_the_number_of_older_ads_must_make_sense(site: Site, number: str) -> None:
    with pytest.raises(SystemExit):
        run("--old-ads", number)
    assert site.asked == []


def test_odd_ad_pages_in_a_row_stop_the_run(site: Site) -> None:
    for number in range(20):
        site.ads[FIRST - 1 - number] = ("$5,000", 49, 2016)
    site.answers["AutoNumAnuncio"] = BLOCKED
    assert run() == 1
    assert len(site.opened) == recheck.MAX_ODD_IN_A_ROW
    assert "neither an ad nor a removed one" in site.popups[0]


def test_many_removed_ads_in_a_row_are_normal(site: Site) -> None:
    for number in range(150):
        have(FIRST + 10 + number)
    assert cli.main(["load"]) == 0
    assert run() == 0
    assert len(site.opened) == 150
    assert rows("SELECT count(*) FROM gone") == [(150,)]


def test_a_crash_partway_still_loads_what_was_saved(site: Site) -> None:
    site.ads[FIRST] = ("$7,500", 49, 2016)
    site.ads[FIRST + 1] = ("$7,500", 49, 2016)
    site.answers[f"AutoNumAnuncio={FIRST + 1}"] = RuntimeError("the window was closed")
    assert run() == 1
    assert "the window was closed" in site.popups[0]
    assert rows(f"SELECT price FROM ads WHERE ad_id = {FIRST}") == [(7500,)]


def test_every_request_waits_two_seconds(site: Site) -> None:
    site.ads[FIRST] = ("$7,500", 49, 2016)
    site.ads[FIRST - 1] = ("$5,000", 49, 2016)
    assert run() == 0
    assert len(site.asked) == 3
    assert site.waits == [2, 2]


def test_it_needs_a_loaded_database(site: Site, capsys: pytest.CaptureFixture[str]) -> None:
    Path("data/market.db").unlink()
    assert run() == 1
    assert "run car-market load first" in capsys.readouterr().err
    assert site.asked == []


def test_prices_that_all_look_different_stop_the_run(site: Site) -> None:
    """The site or our reading of it changed. Opening every ad would be thousands of requests."""
    for number in range(recheck.FEWEST_PRICES_TO_JUDGE):
        have(FIRST + 10 + number, make=48)
        site.ads[FIRST + 10 + number] = ("$1", 48, 2016)
        # Its own page still shows the old price, so it is the results that we read wrong.
        site.answers[f"AutoNumAnuncio={FIRST + 10 + number}"] = Page(
            200, ad_body(FIRST + 10 + number, make=48)
        )
    assert cli.main(["load"]) == 0
    assert run() == 1
    assert len(site.opened) == recheck.PRICES_TO_CONFIRM
    assert [make for make, *_ in site.searched] == [48]
    assert "20 of 20 prices look different" in site.popups[0]


def test_half_of_the_prices_can_be_different(site: Site) -> None:
    changed = recheck.FEWEST_PRICES_TO_JUDGE // 2
    for number in range(recheck.FEWEST_PRICES_TO_JUDGE):
        have(FIRST + 10 + number, make=48)
        price = "$7,500" if number < changed else "$7,900"
        site.ads[FIRST + 10 + number] = (price, 48, 2016)
    assert cli.main(["load"]) == 0
    assert run() == 0
    assert len(site.opened) == changed


def test_a_run_opens_no_more_than_its_limit(
    site: Site, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(recheck, "MOST_TO_OPEN", 2)
    site.ads[FIRST - 1] = ("$5,000", 49, 2016)
    site.ads[FIRST] = ("$7,500", 49, 2016)
    del site.ads[FIRST + 1], site.ads[FIRST + 2]
    assert run() == 1
    assert site.opened == [FIRST, FIRST + 1]
    assert "1 changed or missing ads were left" in site.popups[0]
    assert "0 older ads saved, 1 left" in capsys.readouterr().err
    # The ones just opened are not asked about again, so the next run gets to the rest.
    assert run() == 0
    assert site.opened == [FIRST, FIRST + 1, FIRST + 2, FIRST - 1]


def test_ads_left_at_the_limit_are_counted_once(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit is reached while a few ads are opened to confirm the prices of a make."""
    monkeypatch.setattr(recheck, "MOST_TO_OPEN", 2)
    for number in range(20):
        have(FIRST + 10 + number, make=48)
        site.ads[FIRST + 10 + number] = ("$7,500", 48, 2016)
    assert cli.main(["load"]) == 0
    assert run() == 1
    assert len(site.opened) == 2
    assert site.popups[0].startswith("18 changed or missing ads were left")


def test_a_removed_page_of_another_ad_does_not_prove_a_make_empty(site: Site) -> None:
    have(FIRST + 3, make=60)
    assert cli.main(["load"]) == 0
    other = b"<script>AddDataLog(1, 123, 0, 2, 4);</script><span>Anuncio no disponible</span>"
    site.answers[f"AutoNumAnuncio={FIRST + 3}"] = Page(200, other)
    assert run() == 1
    assert site.popups == [
        "1 results pages could not be read. See the terminal or data/update.log. "
        "1 of our ads opened to a page we could not read. See the terminal or data/update.log"
    ]
    assert rows("SELECT * FROM gone") == []


def test_an_empty_part_we_cannot_check_is_said_out_loud(
    site: Site, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Split by year, the older half has none of our ads that could prove it empty."""
    monkeypatch.setattr(recheck, "LIMIT", 4)
    site.ads[FIRST - 1] = ("$5,000", 49, 1999)
    site.answers["FromYear=0&ToYear=2015"] = BLOCKED
    assert run() == 0
    printed = capsys.readouterr().err
    assert "1 searches showed no ads, and we have none there to check that with" in printed
    assert "ours are all gone" not in printed
    assert "not fully read" in printed


def test_a_parser_crash_on_one_results_page_does_not_stop_the_rest(
    site: Site, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    have(FIRST + 3, make=60)
    site.ads[FIRST + 3] = ("$7,500", 60, 2016)
    assert cli.main(["load"]) == 0
    total = b"1 al 3 de " + b"9" * 5000
    site.answers["Marca=49"] = Page(200, RESULTS.encode().replace(b"1 al 3 de 3", total))
    assert run() == 1
    assert site.opened == [FIRST + 3]
    assert "Toyota 0-" in capsys.readouterr().err.split("the parser crashed: ValueError")[0]
    assert site.popups == ["1 results pages could not be read. See the terminal or data/update.log"]


def test_our_ads_that_open_to_a_bad_page_are_named_once_and_do_not_block_the_rest(
    site: Site, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = list(range(FIRST + 10, FIRST + 19))
    for ad_id in bad:
        have(ad_id)
        site.unlisted.add(ad_id)
        site.ads[ad_id] = ("$7,900", 49, 2016)
        site.answers[f"AutoNumAnuncio={ad_id}"] = BLOCKED
    assert cli.main(["load"]) == 0
    assert run() == 1
    assert site.popups == [
        "9 of our ads opened to a page we could not read. See the terminal or data/update.log"
    ]
    # Two more go bad: 11 in a row would stop the run if all of them were opened each time.
    for ad_id in (FIRST, FIRST + 1):
        site.unlisted.add(ad_id)
        site.answers[f"AutoNumAnuncio={ad_id}"] = BLOCKED
    site.popups.clear()
    before = len(site.opened)
    assert run() == 1
    assert site.popups == [
        "2 of our ads opened to a page we could not read. See the terminal or data/update.log"
    ]
    assert site.opened[before : before + 2] == [FIRST, FIRST + 1]
    assert len(site.opened) == before + 2 + recheck.MOST_TO_TRY_AGAIN
    capsys.readouterr()
    assert run() == 0  # Already told. A few are tried again, in turns, until one opens.
    printed = capsys.readouterr().err
    assert "5 ads opened to a page we could not read" in printed
    assert "6 more that failed before wait for another run" in printed
    site.answers.clear()
    for _ in range(3):
        assert run() == 0
    before = len(site.opened)
    assert run() == 0
    assert len(site.opened) == before


def test_ads_loaded_from_not_ads_are_not_older_ads(site: Site) -> None:
    """A parser fix loaded them, so they are ours. As older ads they took every retry."""
    for number in range(recheck.MOST_TO_TRY_AGAIN + 1):
        have(FIRST - 10 - number, folder="not_ads")
        site.ads[FIRST - 10 - number] = ("$7,900", 49, 2016)
    assert cli.main(["load"]) == 0
    site.ads[FIRST - 1] = ("$5,000", 49, 2016)
    site.answers[f"AutoNumAnuncio={FIRST - 1}"] = BLOCKED
    assert run() == 0
    site.answers.clear()
    assert run() == 0
    assert site.opened == [FIRST - 1, FIRST - 1]
    assert (PAGES / f"{FIRST - 1}.html.gz").exists()


def test_a_block_right_after_another_run_still_stops(site: Site) -> None:
    """Every ad was opened lately, so none is due. One is opened anyway, to tell a block."""
    for make in range(60, 80):
        have(FIRST + make, make=make)
        have(FIRST + make, make=make, days_ago=1, folder="rechecks/a")
    assert cli.main(["load"]) == 0
    site.answers["clasificadosonline"] = BLOCKED
    assert run() == 1
    assert len(site.searched) == recheck.MAX_UNREADABLE_IN_A_ROW
    assert "can't be read" in site.popups[0]


def test_a_block_after_the_most_ads_were_opened_still_stops(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recheck, "MOST_TO_OPEN", 1)
    for make in range(60, 80):
        have(FIRST + make, make=make)
        site.answers[f"Marca={make}"] = BLOCKED
    assert cli.main(["load"]) == 0
    site.ads[FIRST] = ("$7,500", 49, 2016)
    assert run() == 1
    assert len(site.searched) == 1 + recheck.MAX_UNREADABLE_IN_A_ROW


def test_new_prices_on_a_whole_make_go_on_when_its_ads_confirm_them(site: Site) -> None:
    for number in range(recheck.FEWEST_PRICES_TO_JUDGE):
        have(FIRST + 10 + number, make=48)
        site.ads[FIRST + 10 + number] = ("$7,500", 48, 2016)
    assert cli.main(["load"]) == 0
    site.ads[FIRST] = ("$7,500", 49, 2016)
    assert run() == 0
    assert sorted(site.opened) == [
        FIRST,
        *range(FIRST + 10, FIRST + 10 + recheck.FEWEST_PRICES_TO_JUDGE),
    ]


def test_a_site_that_ignores_the_years_stops_the_run(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every half looks as full as the whole, down to each single year since 0."""
    monkeypatch.setattr(recheck, "LIMIT", 3)
    everything = {"Marca": "49", "FromYear": "0", "ToYear": "3000", "offset": "0"}
    site.answers["Marca=49"] = site.results(everything)
    assert run() == 1
    assert len(site.searched) < 20
    assert "the same ads for different years" in site.popups[0]


def test_a_run_reads_no_more_results_pages_than_its_limit(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recheck, "MOST_RESULTS_PAGES", 2)
    for make in range(60, 65):
        have(FIRST + make, make=make)
        site.ads[FIRST + make] = ("$7,900", make, 2016)
    assert cli.main(["load"]) == 0
    assert run() == 1
    assert len(site.searched) == 2
    assert "2 results pages" in site.popups[0]


def test_a_long_list_of_full_years_is_cut_short() -> None:
    """A Windows notification has room for little text."""
    result = recheck.RecheckResult(over_limit=[f"Toyota {year}" for year in range(1990, 2020)])
    problem = recheck.not_whole(result)
    assert problem is not None
    assert problem.startswith("Toyota 1990, Toyota 1991, Toyota 1992 and 27 more are over")


@pytest.mark.parametrize(
    ("ending", "finished"),
    [("whole", True), ("warning", True), ("403", False), ("crash", False), ("no ads", False)],
)
def test_a_run_says_if_it_got_to_its_end(
    site: Site, monkeypatch: pytest.MonkeyPatch, ending: str, finished: bool
) -> None:
    if ending == "warning":
        site.answers[f"AutoNumAnuncio={FIRST}"] = Page(200, b"<html></html>")
        site.ads[FIRST] = ("$5,900", 49, 2016)
    elif ending == "403":
        site.answers["Marca"] = Page(403, b"")
    elif ending == "crash":
        site.answers["Marca"] = RuntimeError("closed")
    elif ending == "no ads":
        with closing(sqlite3.connect("data/market.db")) as connection, connection:
            connection.execute("DELETE FROM ads")
    _, result = cli.recheck_live(PAGES, 0)
    assert result is not None
    assert (result.finished, result.problem is None) == (finished, ending == "whole")
