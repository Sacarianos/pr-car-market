"""Load saved ad pages into a SQLite database that keeps price history. No network."""

import gzip
import json
import re
import sqlite3
import zlib
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, fields
from datetime import UTC, date, datetime
from pathlib import Path

from car_market.ad_page import Ad, AdPageError, RemovedAdError, parse_ad

# Values are stored as the ad wrote them. Lists are JSON, and times are UTC.
SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS ads (
        ad_id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        make_id INTEGER NOT NULL,
        make TEXT NOT NULL,
        model_id INTEGER NOT NULL,
        model TEXT NOT NULL,
        year INTEGER NOT NULL,
        price INTEGER,
        price_note TEXT,
        mileage INTEGER,
        transmission TEXT,
        fuel TEXT,
        condition TEXT,
        town TEXT,
        vehicle_type_id INTEGER,
        dealer_id INTEGER NOT NULL,
        seller_name TEXT,
        phones TEXT NOT NULL,
        inbox_id INTEGER,
        description TEXT,
        photo_urls TEXT NOT NULL,
        photo_date TEXT,
        warnings TEXT NOT NULL,
        first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE IF NOT EXISTS price_history (
        ad_id INTEGER NOT NULL REFERENCES ads,
        seen_at TEXT NOT NULL,
        price INTEGER,
        price_note TEXT,
        PRIMARY KEY (ad_id, seen_at)
    ) STRICT
    """,
    """
    CREATE TABLE IF NOT EXISTS pages (
        ad_id INTEGER NOT NULL REFERENCES ads,
        saved_at TEXT NOT NULL,
        PRIMARY KEY (ad_id, saved_at)
    ) STRICT
    """,
    # When we first saw the ad gone, and when we saw it again, if we did.
    """
    CREATE TABLE IF NOT EXISTS gone (
        ad_id INTEGER NOT NULL REFERENCES ads,
        gone_at TEXT NOT NULL,
        back_at TEXT,
        PRIMARY KEY (ad_id, gone_at)
    ) STRICT
    """,
)
AD_COLUMNS = [f.name for f in fields(Ad)]
PAGES_BETWEEN_PROGRESS_LINES = 1000
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class StoreError(Exception):
    """The database can't be used."""


class PageError(ValueError):
    """One saved page can't be loaded."""


@dataclass
class LoadResult:
    """Ads are counted once each, however many pages they have. The rest is per page."""

    new: int = 0
    changed: int = 0
    unchanged: int = 0
    gone: int = 0  # Not gone before this load, and gone after it.
    back: int = 0
    failures: list[str] = field(default_factory=list[str])
    warnings: list[str] = field(default_factory=list[str])
    warned: int = 0  # Pages with at least one warning.
    set_aside: int = 0  # Pages in not_ads that didn't load.


def load_folder(
    folder: Path, db: Path, log: Callable[[str], object] = lambda _: None
) -> LoadResult:
    """Load every page not loaded yet, oldest first. A crash loads nothing.
    Tries the pages in not_ads too: one may show that an ad is gone, or be a real ad that an
    older parser set aside."""
    result = LoadResult()
    pages = _all_pages(folder)
    set_aside = set(pages) - set(find_pages(folder))

    def failed(path: Path, error: Exception) -> None:
        line = f"{path.relative_to(folder)}: {error}"
        if path not in set_aside:
            result.failures.append(line)
            return
        result.set_aside += 1
        if not isinstance(error, RemovedAdError):  # It could be a real ad the parser can't read.
            result.warnings.append(line)

    found: list[tuple[str, int, Path]] = []
    for path in pages:
        try:
            found.append((page_time(path), _ad_id(path), path))
        except (PageError, OSError) as error:
            failed(path, error)

    status: dict[int, str] = {}
    with closing(sqlite3.connect(db, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")  # Closing without a COMMIT undoes everything.
        for table in SCHEMA:
            connection.execute(table)
        check_columns(connection)
        gone_before = _gone(connection)
        for done, (saved_at, ad_id, path) in enumerate(sorted(found), start=1):
            try:
                outcome, warnings = _load_page(connection, saved_at, ad_id, path)
            except (PageError, AdPageError, OSError) as error:
                failed(path, error)
            else:
                if status.get(ad_id, "unchanged") == "unchanged":
                    status[ad_id] = outcome
                result.warned += bool(warnings)
                result.warnings += [f"{path.relative_to(folder)}: {text}" for text in warnings]
            if done % PAGES_BETWEEN_PROGRESS_LINES == 0:
                log(f"{done} of {len(found)} pages")
        gone_now = _gone(connection)
        connection.execute("COMMIT")

    newly_gone = gone_now - gone_before
    result.gone = len(newly_gone)
    result.back = len(gone_before - gone_now)
    outcomes = list(status.values())
    result.new = outcomes.count("new")
    result.changed = outcomes.count("changed")
    result.unchanged = sum(
        outcome == "unchanged" and ad_id not in newly_gone for ad_id, outcome in status.items()
    )
    return result


def find_pages(folder: Path) -> list[Path]:
    """Saved pages in the folder and below, without the ones the collector set aside."""
    return [path for path in _all_pages(folder) if "not_ads" not in path.relative_to(folder).parts]


def _all_pages(folder: Path) -> list[Path]:
    return sorted(path for pattern in ("*.html", "*.html.gz") for path in folder.rglob(pattern))


def _load_page(
    connection: sqlite3.Connection, saved_at: str, ad_id: int, path: Path
) -> tuple[str, tuple[str, ...]]:
    key = (ad_id, saved_at)
    if connection.execute("SELECT 1 FROM pages WHERE ad_id = ? AND saved_at = ?", key).fetchone():
        return "unchanged", ()
    try:
        html = gzip.decompress(path.read_bytes())
    except (EOFError, gzip.BadGzipFile, zlib.error) as error:
        raise PageError("damaged file") from error
    try:
        ad = parse_ad(html)
    except RemovedAdError as error:
        if _mark_gone(connection, saved_at, ad_id, error.ad_id):
            return "unchanged", ()
        raise
    except AdPageError:
        raise
    except Exception as error:  # One odd page must never cost us the rest of the load.
        raise PageError(f"the parser crashed: {type(error).__name__}: {error}") from error
    if ad.ad_id != ad_id:
        raise PageError(f"holds ad {ad.ad_id} instead")

    before = connection.execute(
        f"SELECT {', '.join(AD_COLUMNS)} FROM ads WHERE ad_id = ?", (ad_id,)
    ).fetchone()
    if before is not None:
        _check_order(connection, saved_at, ad_id)

    values = tuple(_to_sql(getattr(ad, name)) for name in AD_COLUMNS)
    if before is None:
        marks = ", ".join("?" * (len(AD_COLUMNS) + 2))
        connection.execute(
            f"INSERT INTO ads ({', '.join(AD_COLUMNS)}, first_seen, last_seen) VALUES ({marks})",
            (*values, saved_at, saved_at),
        )
    else:
        assignments = ", ".join(f"{name} = ?" for name in AD_COLUMNS)
        connection.execute(
            f"UPDATE ads SET {assignments}, last_seen = ? WHERE ad_id = ?",
            (*values, saved_at, ad_id),
        )
        connection.execute(
            "UPDATE gone SET back_at = ? WHERE ad_id = ? AND back_at IS NULL", (saved_at, ad_id)
        )
    last_price = connection.execute(
        "SELECT price FROM price_history WHERE ad_id = ? ORDER BY seen_at DESC LIMIT 1", (ad_id,)
    ).fetchone()
    # A price we couldn't read is not a price change. The parser warns when that happens.
    unreadable = any(warning.startswith("price ") for warning in ad.warnings)
    if not unreadable and last_price != (ad.price,):
        connection.execute(
            "INSERT INTO price_history VALUES (?, ?, ?, ?)",
            (ad_id, saved_at, ad.price, ad.price_note),
        )
    connection.execute("INSERT INTO pages VALUES (?, ?)", key)
    if before is None:
        return "new", ad.warnings
    return "unchanged" if before == values else "changed", ad.warnings


def _mark_gone(
    connection: sqlite3.Connection, saved_at: str, ad_id: int, named: int | None
) -> bool:
    """Only the site saying so about this very ad counts. False if we never saw the ad before."""
    if named is not None and named != ad_id:
        raise PageError(f"holds ad {named} instead")
    ad = connection.execute("SELECT first_seen FROM ads WHERE ad_id = ?", (ad_id,)).fetchone()
    if ad is None or saved_at < ad[0]:
        return False
    if named is None:
        raise PageError("says an ad is removed but doesn't say which ad")
    _check_order(connection, saved_at, ad_id)
    already = "SELECT 1 FROM gone WHERE ad_id = ? AND back_at IS NULL"
    if not connection.execute(already, (ad_id,)).fetchone():
        connection.execute("INSERT INTO gone VALUES (?, ?, NULL)", (ad_id, saved_at))
    connection.execute("INSERT INTO pages VALUES (?, ?)", (ad_id, saved_at))
    return True


def _gone(connection: sqlite3.Connection) -> set[int]:
    return {row[0] for row in connection.execute("SELECT ad_id FROM gone WHERE back_at IS NULL")}


def _check_order(connection: sqlite3.Connection, saved_at: str, ad_id: int) -> None:
    query = "SELECT max(saved_at) FROM pages WHERE ad_id = ?"
    if saved_at < connection.execute(query, (ad_id,)).fetchone()[0]:
        raise PageError("older than what is loaded for this ad: delete the database and load again")


@contextmanager
def read_only(db: Path) -> Generator[sqlite3.Connection]:
    """Open a database this version can read, without being able to change it."""
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        check_columns(connection)
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'gone'").fetchone():
            raise StoreError("it is from an older version: run car-market load")
        yield connection


def check_columns(connection: sqlite3.Connection) -> None:
    """A database from another version of the parser would mix old and new meanings."""
    columns = [row[1] for row in connection.execute("PRAGMA table_info(ads)")]
    if columns != [*AD_COLUMNS, "first_seen", "last_seen"]:
        raise StoreError(
            "the database has other columns than this version: delete it and load again"
        )


def _ad_id(path: Path) -> int:
    match = re.fullmatch(r"([1-9][0-9]{0,11})\.html\.gz", path.name)
    if match is None:
        raise PageError("not named after an ad id")
    return int(match[1])


def page_time(path: Path) -> str:
    """When the page was saved, from inside the file. Copying a file changes its own date."""
    with path.open("rb") as file:
        header = file.read(8)
    if len(header) < 8 or header[:2] != b"\x1f\x8b":
        raise PageError("not a compressed page, so it has no save time")
    seconds = int.from_bytes(header[4:8], "little")
    if seconds == 0:
        raise PageError("no save time inside the file")
    return datetime.fromtimestamp(seconds, UTC).strftime(TIME_FORMAT)


def _to_sql(value: object) -> object:
    if isinstance(value, tuple):
        return json.dumps(value, ensure_ascii=False)
    return value.isoformat() if isinstance(value, date) else value
