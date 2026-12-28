"""Saved pages in, a SQLite database out. The pages are made up and saved at made-up times."""

import gzip
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from car_market.cli import main
from car_market.crawl import Page, crawl
from car_market.store import load_folder

FIXTURES = Path(__file__).parent / "fixtures"
DAY = 86_400
MONDAY = int(datetime(2026, 12, 7, 12, tzinfo=UTC).timestamp())
PRIVATE = (FIXTURES / "ad_private.html").read_bytes()
DEALER = (FIXTURES / "ad_dealer.html").read_bytes()
REMOVED = b"<span>Anuncio no disponible</span>"


def save(folder: Path, ad_id: int, body: bytes, saved_at: int = MONDAY) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / f"{ad_id}.html.gz"
    page.write_bytes(gzip.compress(body, mtime=saved_at))
    return page


def rows(db: Path, query: str) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(db)) as connection:
        return connection.execute(query).fetchall()


def dump(db: Path) -> list[str]:
    with closing(sqlite3.connect(db)) as connection:
        return list(connection.iterdump())


def counts(folder: Path, db: Path) -> tuple[int, int, int, int]:
    result = load_folder(folder, db)
    return result.new, result.changed, result.unchanged, len(result.failures)


@pytest.fixture
def command_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the load command puts its database, in a temp folder instead of the repo."""
    (tmp_path / "data").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path / "data" / "market.db"


PRICES = "SELECT ad_id, seen_at, price, price_note FROM price_history ORDER BY ad_id, seen_at"
SEEN = "SELECT ad_id, first_seen, last_seen, price FROM ads ORDER BY ad_id"


def test_first_load_stores_each_ad_as_written(tmp_path: Path) -> None:
    save(tmp_path / "pages", 10000001, DEALER)
    save(tmp_path / "pages", 10000002, PRIVATE.replace(b"81000", b"90"), MONDAY + 5)
    db = tmp_path / "market.db"
    assert counts(tmp_path / "pages", db) == (2, 0, 0, 0)
    assert rows(db, SEEN) == [
        (10000001, "2026-12-07T12:00:00Z", "2026-12-07T12:00:00Z", 31500),
        (10000002, "2026-12-07T12:00:05Z", "2026-12-07T12:00:05Z", 7900),
    ]
    assert rows(db, "SELECT mileage FROM ads WHERE ad_id = 10000002") == [(90,)]
    assert rows(
        db, "SELECT phones, photo_date, fuel, warnings FROM ads WHERE ad_id = 10000001"
    ) == [('["7875550101"]', "2026-03-07", None, "[]")]
    assert rows(db, PRICES)[0] == (10000001, "2026-12-07T12:00:00Z", 31500, "Liquidación")


def test_loading_the_same_pages_twice_changes_nothing(tmp_path: Path) -> None:
    save(tmp_path / "pages", 10000001, DEALER)
    save(tmp_path / "pages", 10000002, PRIVATE)
    db = tmp_path / "market.db"
    load_folder(tmp_path / "pages", db)
    before = dump(db)
    assert counts(tmp_path / "pages", db) == (0, 0, 2, 0)
    assert dump(db) == before


def test_a_changed_price_adds_a_row_and_keeps_the_old_one(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    save(tmp_path / "pages", 10000002, PRIVATE)
    load_folder(tmp_path / "pages", db)
    save(tmp_path / "pages", 10000002, PRIVATE.replace(b"$7,900", b"$7,500"), MONDAY + DAY)
    assert counts(tmp_path / "pages", db) == (0, 1, 0, 0)
    assert rows(db, PRICES) == [
        (10000002, "2026-12-07T12:00:00Z", 7900, None),
        (10000002, "2026-12-08T12:00:00Z", 7500, None),
    ]
    assert rows(db, SEEN) == [(10000002, "2026-12-07T12:00:00Z", "2026-12-08T12:00:00Z", 7500)]


def test_a_price_that_disappears_is_a_change(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    save(tmp_path / "pages", 10000002, PRIVATE)
    load_folder(tmp_path / "pages", db)
    save(tmp_path / "pages", 10000002, PRIVATE.replace(b"$7,900", b""), MONDAY + DAY)
    assert counts(tmp_path / "pages", db) == (0, 1, 0, 0)
    assert [row[2] for row in rows(db, PRICES)] == [7900, None]


def test_another_change_updates_the_ad_without_a_price_row(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    save(tmp_path / "pages", 10000002, PRIVATE)
    load_folder(tmp_path / "pages", db)
    save(tmp_path / "pages", 10000002, PRIVATE.replace(b"Dorado", b"Ponce"), MONDAY + DAY)
    assert counts(tmp_path / "pages", db) == (0, 1, 0, 0)
    assert rows(db, "SELECT town FROM ads") == [("Ponce",)]
    assert len(rows(db, PRICES)) == 1


def test_a_recheck_with_no_change_only_moves_last_seen(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    save(tmp_path / "pages", 10000002, PRIVATE)
    load_folder(tmp_path / "pages", db)
    save(tmp_path / "pages", 10000002, PRIVATE, MONDAY + DAY)
    assert counts(tmp_path / "pages", db) == (0, 0, 1, 0)
    assert rows(db, SEEN) == [(10000002, "2026-12-07T12:00:00Z", "2026-12-08T12:00:00Z", 7900)]
    assert len(rows(db, PRICES)) == 1


def test_deleting_the_database_and_loading_again_gives_the_same_one(tmp_path: Path) -> None:
    pages = tmp_path / "pages"
    # The later page sorts first by name, so only the save time gives the right order.
    save(pages / "b", 10000002, PRIVATE)
    load_folder(pages, tmp_path / "daily.db")
    save(pages / "a", 10000002, PRIVATE.replace(b"$7,900", b"$7,500"), MONDAY + DAY)
    save(pages / "a", 10000001, DEALER, MONDAY + DAY)
    load_folder(pages, tmp_path / "daily.db")
    # An ad seen twice in one load counts once.
    assert counts(pages, tmp_path / "rebuilt.db") == (2, 0, 0, 0)
    assert [row[2] for row in rows(tmp_path / "rebuilt.db", PRICES)] == [31500, 7900, 7500]
    for table in ("ads", "price_history", "pages"):
        query = f"SELECT * FROM {table} ORDER BY 1, 2"
        assert rows(tmp_path / "daily.db", query) == rows(tmp_path / "rebuilt.db", query)


def test_bad_pages_are_counted_and_named_and_the_rest_still_load(tmp_path: Path) -> None:
    pages = tmp_path / "pages"
    save(pages, 10000001, DEALER)
    save(pages, 10000009, PRIVATE)
    save(pages, 10000003, (FIXTURES / "forbidden.html").read_bytes())
    save(pages, 10000004, PRIVATE, saved_at=0)
    save(pages, 10000005, PRIVATE).write_bytes(gzip.compress(PRIVATE, mtime=MONDAY)[:200])
    (pages / "10000006.html.gz").write_bytes(b"")
    (pages / "10000007.html").write_bytes(PRIVATE)
    (pages / "notes.html.gz").write_bytes(gzip.compress(PRIVATE, mtime=MONDAY))
    result = load_folder(pages, tmp_path / "market.db")
    assert result.new == 1
    assert dict(line.split(": ", 1) for line in result.failures) == {
        "10000003.html.gz": "not an ad page: no AddDataLog call",
        "10000004.html.gz": "no save time inside the file",
        "10000005.html.gz": "damaged file",
        "10000006.html.gz": "not a compressed page, so it has no save time",
        "10000007.html": "not a compressed page, so it has no save time",
        "10000009.html.gz": "holds ad 10000002 instead",
        "notes.html.gz": "not named after an ad id",
    }


def test_an_absurd_number_does_not_stop_the_load(tmp_path: Path) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    save(pages, 10000001, DEALER)
    save(pages, 10000002, PRIVATE.replace(b"$7,900", b"$99999999999999999999"))
    result = load_folder(pages, db)
    assert (result.new, result.failures) == (2, [])
    assert result.warnings == ["10000002.html.gz: price has 20 digits"]
    assert [row[3] for row in rows(db, SEEN)] == [31500, None]


def test_a_parser_crash_names_the_page_and_the_rest_still_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from car_market import store

    real = store.parse_ad

    def crash_on_the_private_ad(html: bytes) -> object:
        if html == PRIVATE:
            raise RecursionError("too deep")
        return real(html)

    monkeypatch.setattr(store, "parse_ad", crash_on_the_private_ad)
    pages = tmp_path / "pages"
    save(pages, 10000001, DEALER)
    save(pages, 10000002, PRIVATE)
    result = load_folder(pages, tmp_path / "market.db")
    assert (result.new, result.failures) == (
        1,
        ["10000002.html.gz: the parser crashed: RecursionError: too deep"],
    )


def test_an_unreadable_price_is_not_a_price_change(tmp_path: Path) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    for day, price in enumerate([b"$" + b"9" * 20, b"$7,900", b"$" + b"9" * 20, b"$7,900"]):
        page = PRIVATE.replace(b"$7,900", price)
        save(pages, 10000002, page, MONDAY + day * DAY)
        load_folder(pages, db)
    assert rows(db, PRICES) == [(10000002, "2026-12-08T12:00:00Z", 7900, None)]


@pytest.mark.parametrize("note", ["Llame hoy!", "1 solo dueno"])
def test_a_price_replaced_by_a_note_is_a_change(tmp_path: Path, note: str) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    for day, price in enumerate([b"$7,900", note.encode()]):
        save(pages, 10000002, PRIVATE.replace(b"$7,900", price), MONDAY + day * DAY)
        load_folder(pages, db)
    assert [row[2:] for row in rows(db, PRICES)] == [(7900, None), (None, note)]


def test_an_odd_price_is_not_a_price_change(tmp_path: Path) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    for day, price in enumerate([b"$7,900", b"$7.900", b"7,900", b"$ call", b"$7,900"]):
        save(pages, 10000002, PRIVATE.replace(b"$7,900", price), MONDAY + day * DAY)
        load_folder(pages, db)
    assert rows(db, PRICES) == [(10000002, "2026-12-07T12:00:00Z", 7900, None)]


def test_a_failed_page_is_tried_again(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    save(tmp_path / "pages", 10000002, b"half a page")
    assert counts(tmp_path / "pages", db) == (0, 0, 0, 1)
    save(tmp_path / "pages", 10000002, PRIVATE)
    assert counts(tmp_path / "pages", db) == (1, 0, 0, 0)


def test_a_page_older_than_the_ad_is_refused(tmp_path: Path) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    save(pages / "new", 10000002, PRIVATE, MONDAY + DAY)
    load_folder(pages, db)
    before = dump(db)
    save(pages / "old", 10000002, PRIVATE.replace(b"$7,900", b"$8,500"))
    result = load_folder(pages, db)
    assert result.failures == [
        "old/10000002.html.gz: older than what is loaded for this ad: "
        "delete the database and load again"
    ]
    assert dump(db) == before


def test_an_old_bad_page_keeps_its_own_error(tmp_path: Path) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    save(pages / "old", 10000002, b"half a page")
    save(pages / "new", 10000002, PRIVATE, MONDAY + DAY)
    for _ in range(2):
        assert load_folder(pages, db).failures == [
            "old/10000002.html.gz: not an ad page: no AddDataLog call"
        ]


def test_a_page_set_aside_by_mistake_loads_once_the_parser_reads_it(tmp_path: Path) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    save(pages, 10000002, PRIVATE)
    save(pages / "not_ads", 10000001, DEALER, MONDAY + 5)
    save(pages / "not_ads", 10000003, REMOVED)
    first = load_folder(pages, db)
    assert (first.new, first.failures, first.set_aside) == (2, [], 1)
    assert rows(db, SEEN)[0][:3] == (10000001, "2026-12-07T12:00:05Z", "2026-12-07T12:00:05Z")
    again = load_folder(pages, db)
    assert (again.new, again.unchanged, again.failures, again.set_aside) == (0, 2, [], 1)


@pytest.mark.parametrize(
    ("ad_id", "body", "saved_at", "reason"),
    [
        (10000009, REMOVED, MONDAY, None),
        (10000009, b"new design", MONDAY, "not an ad page: no AddDataLog call"),
        (10000009, DEALER, MONDAY, "holds ad 10000001 instead"),
        (10000002, PRIVATE.replace(b"$7,900", b"$1"), MONDAY - DAY, "older than what is loaded"),
        (10000009, DEALER, 0, "no save time inside the file"),
    ],
)
def test_a_set_aside_page_is_named_unless_the_ad_was_removed(
    tmp_path: Path, ad_id: int, body: bytes, saved_at: int, reason: str | None
) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    save(pages, 10000002, PRIVATE)
    load_folder(pages, db)
    before = dump(db)
    save(pages / "not_ads", ad_id, body, saved_at)
    result = load_folder(pages, db)
    assert (result.new, result.changed, result.failures, result.set_aside) == (0, 0, [], 1)
    assert [text.partition(": ")[0] for text in result.warnings] == (
        [f"not_ads/{ad_id}.html.gz"] if reason else []
    )
    assert reason is None or reason in result.warnings[0]
    assert dump(db) == before


def test_pages_that_were_not_ads_are_left_out_and_counted(tmp_path: Path) -> None:
    save(tmp_path / "pages", 10000002, PRIVATE)
    save(tmp_path / "pages" / "not_ads", 10000003, b"gone")
    result = load_folder(tmp_path / "pages", tmp_path / "market.db")
    assert (result.new, result.failures, result.set_aside) == (1, [], 1)


def test_a_crash_leaves_the_database_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages, db = tmp_path / "pages", tmp_path / "market.db"
    save(pages, 10000002, PRIVATE)
    load_folder(pages, db)
    before = dump(db)
    save(pages, 10000001, DEALER, MONDAY + DAY)
    save(pages, 10000003, PRIVATE, MONDAY + 2 * DAY)

    from car_market import store

    real = store.parse_ad

    def crash_on_the_second(html: bytes) -> object:
        if html == PRIVATE:
            raise KeyboardInterrupt
        return real(html)

    monkeypatch.setattr(store, "parse_ad", crash_on_the_second)
    with pytest.raises(KeyboardInterrupt):
        load_folder(pages, db)
    assert dump(db) == before


def test_pages_from_the_collector_carry_their_save_time(tmp_path: Path) -> None:
    """The load depends on this, and newer Python versions stop writing it by default."""
    before = datetime.now(UTC).replace(microsecond=0)
    crawl(
        lambda _: Page(200, PRIVATE),
        tmp_path / "pages",
        start=10000002,
        count=1,
        sleep=lambda _: None,
    )
    db = tmp_path / "market.db"
    assert counts(tmp_path / "pages", db) == (1, 0, 0, 0)
    first_seen = datetime.fromisoformat(rows(db, "SELECT first_seen FROM ads")[0][0])
    assert before <= first_seen <= datetime.now(UTC)


def test_progress_counts_every_page_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("car_market.store.PAGES_BETWEEN_PROGRESS_LINES", 2)
    save(tmp_path / "pages", 10000001, DEALER)
    save(tmp_path / "pages", 10000002, PRIVATE)
    for ad_id in (10000003, 10000004, 10000005):
        save(tmp_path / "pages", ad_id, b"half a page")
    lines: list[str] = []
    load_folder(tmp_path / "pages", tmp_path / "market.db", lines.append)
    assert lines == ["2 of 5 pages", "4 of 5 pages"]


def test_load_command_prints_the_counts(
    tmp_path: Path, command_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    save(tmp_path / "pages", 10000001, DEALER)
    command = ["load", str(tmp_path / "pages")]
    assert main(command) == 0
    assert "ads: 1 new, 0 changed, 0 unchanged. pages: 0 failed" in capsys.readouterr().err
    assert rows(command_db, "SELECT ad_id FROM ads") == [(10000001,)]
    save(tmp_path / "pages", 10000003, b"half a page")
    assert main(command) == 1
    printed = capsys.readouterr().err
    assert "10000003.html.gz: not an ad page" in printed
    assert "ads: 0 new, 0 changed, 1 unchanged. pages: 1 failed" in printed


@pytest.mark.usefixtures("command_db")
def test_load_command_shows_and_counts_warnings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    save(tmp_path / "pages", 10000001, DEALER.replace(b"Usado_Small.png", b"mystery.png"))
    save(tmp_path / "pages" / "not_ads", 10000003, b"gone")
    assert main(["load", str(tmp_path / "pages")]) == 0
    printed = capsys.readouterr().err
    assert "10000001.html.gz: unknown condition badge: mystery.png" in printed
    assert "pages: 0 failed, 1 with warnings, 1 in not_ads left out" in printed


def test_load_command_stops_on_an_empty_folder(
    tmp_path: Path, command_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["load", str(tmp_path)]) == 1
    assert "no saved pages" in capsys.readouterr().err
    assert not command_db.exists()


@pytest.mark.parametrize("kind", ["not a database", "other columns"])
def test_load_command_refuses_a_database_it_does_not_know(
    kind: str, tmp_path: Path, command_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = command_db
    if kind == "not a database":
        db.write_text("some notes that are long enough to not look like a database\n" * 20)
    else:
        with closing(sqlite3.connect(db)) as connection:
            connection.execute("CREATE TABLE ads (ad_id INTEGER, colour TEXT)")
    before = db.read_bytes()
    save(tmp_path / "pages", 10000001, DEALER)
    assert main(["load", str(tmp_path / "pages")]) == 1
    assert "nothing loaded" in capsys.readouterr().err
    assert db.read_bytes() == before
