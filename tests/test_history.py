"""Rechecked pages in, price changes and gone ads out. The pages are made up."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from test_store import DAY, DEALER, FIXTURES, MONDAY, PRIVATE, dump, rows, save

from car_market.cli import main
from car_market.store import load_folder

GONE = "SELECT ad_id, gone_at, back_at FROM gone ORDER BY ad_id, gone_at"
TUESDAY, WEDNESDAY, THURSDAY = (MONDAY + day * DAY for day in (1, 2, 3))


def removed(ad_id: int) -> bytes:
    call = f"<script>AddDataLog(1, {ad_id}, 0, 2, 4);</script>"
    return call.encode() + b"<span>Anuncio no disponible</span>"


def cheaper(price: str) -> bytes:
    return PRIVATE.replace(b"$7,900", price.encode())


@pytest.fixture
def pages(tmp_path: Path) -> Path:
    save(tmp_path / "pages", 10000002, PRIVATE)
    return tmp_path / "pages"


@pytest.mark.parametrize("folder", ["not_ads", "recheck", "recheck/not_ads", "not_ads/recheck"])
def test_an_ad_the_site_says_is_removed_is_gone(pages: Path, tmp_path: Path, folder: str) -> None:
    db = tmp_path / "market.db"
    load_folder(pages, db)
    save(pages / folder, 10000002, removed(10000002), TUESDAY)
    first = load_folder(pages, db)
    assert (first.gone, first.back, first.unchanged, first.set_aside) == (1, 0, 0, 0)
    assert (first.failures, first.warnings) == ([], [])
    assert rows(db, GONE) == [(10000002, "2026-12-08T12:00:00Z", None)]
    assert rows(db, "SELECT price, last_seen FROM ads") == [(7900, "2026-12-07T12:00:00Z")]
    before = dump(db)
    again = load_folder(pages, db)
    assert (again.gone, again.back, again.failures, again.set_aside) == (0, 0, [], 0)
    assert dump(db) == before


def test_an_ad_stays_gone_from_the_first_time_we_saw_it_gone(pages: Path, tmp_path: Path) -> None:
    save(pages / "a", 10000002, removed(10000002), TUESDAY)
    save(pages / "b", 10000002, removed(10000002), WEDNESDAY)
    result = load_folder(pages, tmp_path / "market.db")
    assert (result.new, result.gone) == (1, 1)
    assert rows(tmp_path / "market.db", GONE) == [(10000002, "2026-12-08T12:00:00Z", None)]


@pytest.mark.parametrize("one_load", [True, False])
def test_an_ad_can_come_back_and_go_again(pages: Path, tmp_path: Path, one_load: bool) -> None:
    db = tmp_path / "market.db"
    seen: list[tuple[int, int]] = []
    steps = [
        ("a", removed(10000002), TUESDAY),
        ("b", cheaper("$7,500"), WEDNESDAY),
        ("c", removed(10000002), THURSDAY),
    ]
    for folder, body, saved_at in steps:
        save(pages / folder, 10000002, body, saved_at)
        if not one_load:
            result = load_folder(pages, db)
            seen.append((result.gone, result.back))
    load_folder(pages, db)
    assert seen == ([] if one_load else [(1, 0), (0, 1), (1, 0)])
    assert rows(db, GONE) == [
        (10000002, "2026-12-08T12:00:00Z", "2026-12-09T12:00:00Z"),
        (10000002, "2026-12-10T12:00:00Z", None),
    ]


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ((FIXTURES / "forbidden.html").read_bytes(), "no AddDataLog call"),
        (b"", "no AddDataLog call"),
        (b"new design", "no AddDataLog call"),
        (DEALER, "holds ad 10000001 instead"),
        (removed(10000001), "holds ad 10000001 instead"),
        (b"<span>Anuncio no disponible</span>", "doesn't say which ad"),
    ],
)
def test_anything_short_of_proof_is_named_and_never_gone(
    pages: Path, tmp_path: Path, body: bytes, problem: str
) -> None:
    save(pages / "recheck" / "not_ads", 10000002, body, TUESDAY)
    result = load_folder(pages, tmp_path / "market.db")
    assert (result.gone, result.set_aside) == (0, 1)
    assert len(result.warnings) == 1
    assert problem in result.warnings[0]
    assert rows(tmp_path / "market.db", GONE) == []


def test_an_id_that_was_empty_before_the_ad_is_not_gone(pages: Path, tmp_path: Path) -> None:
    save(pages / "not_ads", 10000002, removed(10000002), MONDAY - DAY)
    save(pages / "not_ads", 10000003, removed(10000003), TUESDAY)
    result = load_folder(pages, tmp_path / "market.db")
    assert (result.gone, result.set_aside, result.warnings) == (0, 2, [])
    assert rows(tmp_path / "market.db", GONE) == []


@pytest.mark.parametrize("late", [PRIVATE, removed(10000002)])
@pytest.mark.parametrize("last", [PRIVATE, removed(10000002)])
def test_a_recheck_older_than_the_last_one_is_refused(
    pages: Path, tmp_path: Path, late: bytes, last: bytes
) -> None:
    db = tmp_path / "market.db"
    save(pages / "b", 10000002, last, WEDNESDAY)
    load_folder(pages, db)
    before = dump(db)
    save(pages / "a", 10000002, late, TUESDAY)
    result = load_folder(pages, db)
    assert len(result.failures) == 1
    assert "older than what is loaded" in result.failures[0]
    assert dump(db) == before


def test_the_load_and_the_report_show_what_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "data").mkdir()
    monkeypatch.chdir(tmp_path)
    pages = tmp_path / "pages"
    # What each ad asked, one page a day.
    asked = {
        10000011: ["$7,900", "$7,500"],
        10000012: ["$7,900", "$8,500"],
        10000013: ["$7,900", "$7,000", "$7,900"],
        10000014: ["$7,900", ""],
        10000015: ["$1", "$7,900"],
        10000016: ["$7,900", "$7,900"],
        10000017: ["$1", "$9,000", "$8,000"],
    }
    for ad_id, prices in asked.items():
        for day, price in enumerate(prices):
            body = cheaper(price).replace(b"10000002", str(ad_id).encode())
            save(pages / str(day), ad_id, body, MONDAY + day * DAY)
    save(pages / "3", 10000016, removed(10000016), THURSDAY)
    assert main(["load", str(pages)]) == 0
    assert "1 ads gone, 0 back" in capsys.readouterr().err
    assert main(["report"]) == 0
    assert capsys.readouterr().out.endswith(
        "\n\nSince we first saw each ad, of every kind\n"
        "      6  changed price\n"
        "      2  ask less now\n"
        "      1  ask more now\n"
        "      1  gone, sold or not\n"
    )


def test_the_report_on_a_database_from_before_says_what_to_run(
    pages: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "data").mkdir()
    monkeypatch.chdir(tmp_path)
    assert main(["load", str(pages)]) == 0
    with closing(sqlite3.connect(tmp_path / "data" / "market.db")) as connection:
        connection.execute("DROP TABLE gone")
    assert main(["report"]) == 1
    assert "run car-market load" in capsys.readouterr().err
    assert main(["load", str(pages)]) == 0
    assert main(["report"]) == 0


@pytest.mark.parametrize(("price", "counted"), [("$7,500", (1, 0)), ("$7,900", (0, 1))])
def test_an_ad_gone_and_back_in_one_load_is_still_counted(
    pages: Path, tmp_path: Path, price: str, counted: tuple[int, int]
) -> None:
    db = tmp_path / "market.db"
    load_folder(pages, db)
    save(pages / "a", 10000002, removed(10000002), TUESDAY)
    save(pages / "b", 10000002, cheaper(price), WEDNESDAY)
    result = load_folder(pages, db)
    assert (result.changed, result.unchanged) == counted
    assert (result.gone, result.back) == (0, 0)


@pytest.mark.parametrize("back_between", [False, True])
def test_a_gone_ad_that_is_still_gone_is_counted_as_unchanged(
    pages: Path, tmp_path: Path, back_between: bool
) -> None:
    db = tmp_path / "market.db"
    save(pages / "a", 10000002, removed(10000002), TUESDAY)
    load_folder(pages, db)
    if back_between:
        save(pages / "b", 10000002, PRIVATE, WEDNESDAY)
    save(pages / "c", 10000002, removed(10000002), THURSDAY)
    result = load_folder(pages, db)
    assert (result.new, result.changed, result.unchanged) == (0, 0, 1)
    assert (result.gone, result.back) == (0, 0)


@pytest.mark.parametrize("name", ["10000003.html", "recheck/10000003.html"])
def test_an_uncompressed_page_in_not_ads_is_named(pages: Path, tmp_path: Path, name: str) -> None:
    path = pages / "not_ads" / name
    path.parent.mkdir(parents=True)
    path.write_bytes(removed(10000003))
    result = load_folder(pages, tmp_path / "market.db")
    assert (result.new, result.set_aside, result.failures) == (1, 1, [])
    assert len(result.warnings) == 1
    assert f"not_ads/{name}: not a compressed page" in result.warnings[0]
