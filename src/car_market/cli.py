"""Command line entry point."""

import argparse
import csv
import gzip
import json
import sqlite3
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from dataclasses import asdict, fields, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from car_market import __version__, daily, history
from car_market.ad_page import Ad, AdPageError, parse_ad
from car_market.clean import clean_ads, summary
from car_market.crawl import SECONDS_BETWEEN_REQUESTS, crawl, one_at_a_time
from car_market.public import COLUMNS, Numbers, PublicDataError, Row, public_numbers
from car_market.recheck import RecheckResult, recheck
from car_market.store import StoreError, find_pages, load_folder
from car_market.upload import ADDRESS_FILE, UploadError, check_it_fits, read_address, upload
from car_market.us_download import (
    FINISHED,
    MOST_CALLS,
    UsDownloadError,
    download,
    plan,
    read_key,
    web_get,
)
from car_market.us_gap import UsDataError, compare, read_saved, table

DATABASE = Path("data/market.db")
PAGES = Path("data/pages")
US_PRICES = Path("data/us")
OLD_ADS = 2000  # The most older ads a recheck saves.
LAST_UPDATE = Path("data/last_update.txt")  # The day the last whole one started.
LAST_TRY = Path("data/last_try.txt")  # When the last one started, whole or not.
# The newest numbers, one table a file, to look at. An upload sends them, and for the regions every
# day of REGION_DAYS.
TO_UPLOAD = Path("data/upload")
REGION_DAYS = Path("data/regions")  # The result of each day, one file each.
# The day of the last upload. Without it an update uploads nothing, so the first one is by hand.
LAST_UPLOAD = Path("data/last_upload.txt")
DAYS_BETWEEN_UPDATES = 3  # About twice a week.
UPDATE_HOUR = 19  # 7 PM. The Windows task in scripts/schedule.sh starts then too.
# Outside the project folder, so runs from two copies of it can't overlap either.
LOCK = Path.home() / ".cache" / "car-market.lock"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="car-market")
    parser.add_argument("--version", action="version", version=f"car-market {__version__}")
    commands = parser.add_subparsers(dest="command")
    parse = commands.add_parser("parse", help="print saved ad pages as CSV")
    parse.add_argument("folder", type=Path)
    load = commands.add_parser("load", help="load saved ad pages into the database")
    load.add_argument("folder", type=Path, nargs="?", default=PAGES)
    commands.add_parser("report", help="show how many ads the analysis counts, and why not all")
    scrape = commands.add_parser("scrape", help="save ad pages with a browser window, by ad id")
    scrape.add_argument("--start", type=int, required=True, help="first ad id")
    scrape.add_argument("--count", type=int, default=20, help="how many ids to try")
    scrape.add_argument("--folder", type=Path, default=PAGES)
    scrape.add_argument("--live", action="store_true", help="really open the site")
    every_day = commands.add_parser("daily", help="save and load the ads since the last run")
    every_day.add_argument("--live", action="store_true", help="really open the site")
    every_day.add_argument("--start", type=int, help="first ad id, to pass one that always fails")
    again = commands.add_parser("recheck", help="look for new prices, removed ads, and older ads")
    again.add_argument("--live", action="store_true", help="really open the site")
    again.add_argument(
        "--old-ads", type=count_of_ads, default=OLD_ADS, help="most older ads to save"
    )
    update = commands.add_parser("update", help="run daily, then recheck")
    update.add_argument("--live", action="store_true", help="really open the site")
    update.add_argument(
        "--if-due",
        action="store_true",
        help=f"do nothing until 7 PM, {DAYS_BETWEEN_UPDATES} days after the last one",
    )
    prices = commands.add_parser("us-prices", help="save US used car ads from Auto.dev")
    prices.add_argument("--live", action="store_true", help="really ask Auto.dev")
    prices.add_argument("--most-calls", type=int, default=MOST_CALLS, help="most calls in one run")
    gap = commands.add_parser("us-gap", help="compare asking prices here with the US")
    online = commands.add_parser("upload", help="send the public numbers to the website")
    online.add_argument("--live", action="store_true", help="really send them")
    for command in (prices, gap, online):
        command.add_argument("--db", type=Path, default=DATABASE)
        command.add_argument("--folder", type=Path, default=US_PRICES)
    args = parser.parse_args(argv)
    if args.command == "parse":
        return parse_folder(args.folder)
    if args.command == "load":
        return load_pages(args.folder)
    if args.command == "report":
        return report()
    if args.command == "us-prices":
        return us_prices(args.db, args.folder, args.live, args.most_calls)
    if args.command == "us-gap":
        return us_gap(args.db, args.folder)
    if args.command == "upload":
        return upload_by_hand(args.db, args.folder, args.live)
    if args.command in {"scrape", "daily", "recheck", "update"}:
        return run_live(args)
    parser.print_help()
    return 0


def run_live(args: argparse.Namespace) -> int:
    """The commands that open the site, one at a time."""
    if not args.live:
        print("nothing requested: add --live to open the site", file=sys.stderr)
        return 1
    if args.command == "update" and args.if_due:
        now = datetime.now().astimezone()
        print(f"checking at {now:%Y-%m-%d %H:%M}", file=sys.stderr)
        if not is_due(now.replace(tzinfo=None), lambda line: print(line, file=sys.stderr)):
            return 0
    with one_at_a_time(LOCK) as free:
        if not free:
            print("nothing requested: another run is going", file=sys.stderr)
            if args.command == "update":
                _tell_update("did not start, because another run is going")
            return 1
        if args.command == "scrape":
            return scrape_live(args.folder, args.start, args.count)
        if args.command == "daily":
            return daily_live(PAGES, args.start)[0]
        if args.command == "recheck":
            return recheck_live(PAGES, args.old_ads)[0]
        try:
            return update_live(PAGES)
        except Exception as error:  # Nobody watches this run, so its popup has to say so.
            traceback.print_exc()
            _tell_update(f"stopped: {type(error).__name__}: {error}")
            return 1


def count_of_ads(text: str) -> int:
    if not text.isdecimal():
        raise argparse.ArgumentTypeError(f"not a number of ads: {text}")
    return int(text)


def scrape_live(folder: Path, start: int, count: int) -> int:
    from car_market.browser import open_browser  # Slow to import, and only needed here.

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    with open_browser() as fetch:
        result = crawl(fetch, folder, start=start, count=count, sleep=time.sleep, log=log)
    log(
        f"{result.saved} saved, {result.skipped} already saved, "
        f"{result.missed} not ads, {result.failed} failed requests"
    )
    if result.stopped:
        log(f"stopped early: {result.stopped}")
    return 1 if result.stopped else 0


def daily_live(folder: Path, start: int | None) -> tuple[int, daily.DailyResult | None]:
    from car_market.browser import open_browser  # Slow to import, and only needed here.

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    newest = daily.newest_ad(folder)
    if newest is None:
        log(f"no saved ads in {folder}: run car-market scrape first")
        return 1, None
    result = daily.collect(open_browser, folder, newest, start=start, sleep=time.sleep, log=log)
    log(
        f"{result.found} ads found, {result.gaps_filled} of them recent gaps. "
        f"{result.failed} failed requests"
    )
    return _load_and_tell("daily run", folder, result.problem), result


def recheck_live(folder: Path, old_ads: int) -> tuple[int, RecheckResult | None]:
    from car_market.browser import open_browser  # Slow to import, and only needed here.

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    if not DATABASE.exists():
        log(f"no database at {DATABASE}: run car-market load first")
        return 1, None
    now = datetime.now(UTC)
    try:
        result = recheck(
            open_browser, folder, DATABASE, old_ads=old_ads, now=now, sleep=time.sleep, log=log
        )
    except (StoreError, sqlite3.Error) as error:
        log(f"nothing rechecked: {DATABASE}: {error}")
        return 1, None
    left = "older ads not counted" if result.older_left is None else f"{result.older_left} left"
    log(
        f"{len(result.listed)} ads listed on {result.pages} results pages. "
        f"{result.unreadable} results pages could not be read. {result.failed} failed requests\n"
        f"opened {result.other_price} with another price and {result.missing} that were not "
        f"listed. {result.older} older ads saved, {left}\n"
        f"{result.odd} ads opened to a page we could not read, and {result.held_back} more that "
        f"failed before wait for another run. {result.unproven} searches showed "
        "no ads, and we have none there to check that with"
    )
    return _load_and_tell("recheck", folder, result.problem), result


def update_live(folder: Path) -> int:
    """A daily run, then a recheck. One that didn't finish is due again at the next 7 PM."""

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    now = datetime.now().astimezone().replace(tzinfo=None)
    log(f"update, {now:%Y-%m-%d %H:%M}")
    LAST_TRY.write_text(f"{now:%Y-%m-%dT%H:%M:%S}\n")
    failed, found = daily_live(folder, None)
    if found is None:
        _tell_update("did not finish. See the terminal or data/update.log")
        return 1
    if found.problem:
        log("no recheck, because the daily run had a problem")
        return 1
    time.sleep(SECONDS_BETWEEN_REQUESTS)  # Each half starts its own count of the delay.
    recheck_failed, again = recheck_live(folder, OLD_ADS)
    if again is None:
        _tell_update("did not finish. See the terminal or data/update.log")
        return 1
    if not again.finished:
        return 1
    LAST_UPDATE.write_text(f"{now.date()}\n")
    if failed or recheck_failed:
        return 1
    new = found.found - found.gaps_filled
    opened = again.other_price + again.missing + again.older
    done = f"done: {new} new ads, {opened} older ones opened again or saved"
    if not LAST_UPLOAD.exists():
        _tell_update(done)
        return 0
    try:
        upload_numbers(DATABASE, US_PRICES, log)
    except Exception as error:  # The ads are saved. Only the website is behind.
        traceback.print_exc()
        _tell_update(f"{done}. The upload to the website failed: {error}")
        return 1
    _tell_update(f"{done}. The website has the new numbers")
    return 0


def upload_by_hand(db: Path, folder: Path, live: bool) -> int:
    """Without --live, only save what would go to the website, to look at it."""

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    with one_at_a_time(LOCK) as free:
        if not free:
            log("nothing uploaded: another run is going")
            return 1
        try:
            if live:
                upload_numbers(db, folder, log)
                log("uploaded. From now on, each update uploads its numbers too")
                return 0
            save_numbers(work_out(db, folder), log)
        except (StoreError, sqlite3.Error, UsDataError, PublicDataError, UploadError) as error:
            log(f"nothing uploaded: {error}")
            return 1
    log("nothing uploaded: add --live to send them")
    return 1


def upload_numbers(db: Path, folder: Path, log: Callable[[str], None]) -> None:
    numbers = work_out(db, folder)
    save_numbers(numbers, log)  # To look at, also when the website refuses them.
    address = read_address(ADDRESS_FILE)
    # Before the day of the regions is saved, because a saved day is never changed.
    check_it_fits(numbers, address)
    regions = keep_regions(numbers.tables["region_results"])
    upload(replace(numbers, tables=numbers.tables | {"region_results": regions}), address)
    LAST_UPLOAD.write_text(f"{datetime.now().date()}\n")


def work_out(db: Path, folder: Path) -> Numbers:
    if not db.exists():
        raise PublicDataError(f"no database at {db}: run car-market load first")
    months = _us_months(folder)
    if not months:
        raise PublicDataError(f"no US ads in {folder}")
    marker = months[-1] / FINISHED
    try:
        saved_on = date.fromisoformat(marker.read_text().strip())
    except ValueError:
        raise PublicDataError(f"{marker} has no date in it: run us-prices --live again") from None
    return public_numbers(clean_ads(db), read_saved(months[-1]).ads, saved_on)


def keep_regions(today: list[Row]) -> list[Row]:
    """Save today's result, and give back every day's. The first one of a day stays as it is."""
    REGION_DAYS.mkdir(parents=True, exist_ok=True)
    file = REGION_DAYS / f"{today[0]['ads_on']}.json"
    if not file.exists():
        half = file.with_suffix(".part")  # So a run that stops here leaves no broken day.
        half.write_text(json.dumps(today, ensure_ascii=False, indent=1) + "\n")
        half.rename(file)
    days = sorted(REGION_DAYS.glob("*.json"))
    return [row for day in days for row in json.loads(day.read_text())]


def save_numbers(numbers: Numbers, log: Callable[[str], None]) -> None:
    TO_UPLOAD.mkdir(parents=True, exist_ok=True)
    for name, rows in numbers.tables.items():
        with (TO_UPLOAD / f"{name}.csv").open("w", newline="") as file:
            writer = csv.DictWriter(file, COLUMNS[name])
            writer.writeheader()
            writer.writerows(rows)
        log(f"{len(rows):7,}  {name}")
    for line in numbers.left_out:
        log(f"left out: {line}")
    log(f"saved in {TO_UPLOAD}")


def is_due(now: datetime, log: Callable[[str], None]) -> bool:
    """From 7 PM, 3 days after the last whole update, and on until there is one. So a laptop that
    was off then catches up when it is back on. One that stopped waits for the next 7 PM, so
    signing in again does not send a blocked run back to the site."""
    hour = timedelta(hours=UPDATE_HOUR)
    times: list[datetime] = []
    if last := _saved_time(LAST_UPDATE, log):
        times.append(last + timedelta(days=DAYS_BETWEEN_UPDATES) + hour)
    if tried := _saved_time(LAST_TRY, log):
        next_7_pm = datetime(tried.year, tried.month, tried.day) + hour
        times.append(next_7_pm if tried < next_7_pm else next_7_pm + timedelta(days=1))
    due = max(times, default=now)
    if now < due:
        log(f"not due until {due:%Y-%m-%d %H:%M}")
    return now >= due


def _tell_update(text: str) -> None:
    print(text, file=sys.stderr)
    if reason := daily.notify("update", text):
        print(f"no Windows notification: {reason}", file=sys.stderr)


def _saved_time(file: Path, log: Callable[[str], None]) -> datetime | None:
    if not file.exists():
        return None
    text = file.read_text().strip()
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        log(f"{file} has no date in it: {text!r}")
        return None


def _load_and_tell(run: str, folder: Path, problem: str | None) -> int:
    """Load what a run saved, and show each problem in the terminal and as a notification."""

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    problems = [problem] if problem else []
    if load_pages(folder):
        problems.append("some saved ads did not load. See the terminal or data/update.log")
    for problem in problems:
        log(problem)
        if reason := daily.notify(run, problem):
            log(f"no Windows notification: {reason}")
    return 1 if problems else 0


def parse_folder(folder: Path) -> int:
    pages = sorted([*folder.glob("*.html"), *folder.glob("*.html.gz")])
    if not pages:
        print(f"no .html or .html.gz files in {folder}", file=sys.stderr)
        return 1
    writer = csv.DictWriter(sys.stdout, [field.name for field in fields(Ad)], lineterminator="\n")
    writer.writeheader()
    failed = 0
    warned = 0
    for page in pages:
        try:
            raw = page.read_bytes()
            ad = parse_ad(gzip.decompress(raw) if page.suffix == ".gz" else raw)
        except AdPageError as error:
            failed += 1
            print(f"{page.name}: {error}", file=sys.stderr)
            continue
        warned += bool(ad.warnings)
        for warning in ad.warnings:
            print(f"{page.name}: ad {ad.ad_id}: {warning}", file=sys.stderr)
        lists = {
            "phones": " ".join(ad.phones),
            "photo_urls": " ".join(ad.photo_urls),
            "warnings": "; ".join(ad.warnings),
        }
        writer.writerow(asdict(ad) | lists)
    print(f"{len(pages) - failed} parsed, {failed} failed, {warned} with warnings", file=sys.stderr)
    return 1 if failed else 0


def load_pages(folder: Path) -> int:
    def log(line: str) -> None:
        print(line, file=sys.stderr)

    if not find_pages(folder):
        log(f"no saved pages in {folder}")
        return 1
    try:
        result = load_folder(folder, DATABASE, log)
    except (StoreError, sqlite3.Error) as error:
        log(f"nothing loaded: {DATABASE}: {error}")
        return 1
    for line in [*result.warnings, *result.failures]:
        log(line)
    log(
        f"ads: {result.new} new, {result.changed} changed, {result.unchanged} unchanged. "
        f"pages: {len(result.failures)} failed, {result.warned} with warnings, "
        f"{result.set_aside} in not_ads left out"
    )
    log(f"{result.gone} ads gone, {result.back} back")
    return 1 if result.failures else 0


def us_prices(db: Path, folder: Path, live: bool, most_calls: int) -> int:
    """Save this month's US ads. Without --live, only say how many calls it would take."""

    def log(line: str) -> None:
        print(line, file=sys.stderr)

    if not db.exists():
        log(f"no database at {db}: run car-market load first")
        return 1
    month = folder / f"{datetime.now():%Y-%m}"
    try:
        queries = plan(clean_ads(db))
        new = sum(not (month / query.file_name()).exists() for query in queries)
        if not live:
            log(f"nothing requested: add --live to ask Auto.dev. At most {new} calls")
            return 1
        result = download(
            queries,
            month,
            web_get,
            key=read_key(),
            sleep=time.sleep,
            log=log,
            most_calls=most_calls,
        )
    except (StoreError, sqlite3.Error, UsDownloadError, OSError) as error:
        log(str(error))
        return 1
    left = "" if result.calls_left is None else f", {result.calls_left} calls left this month"
    log(f"{result.asked} calls made, {result.saved_before} answers saved before{left}")
    for query in result.empty:
        log(f"no US ads at all for {query}: check the name in us_versions.py")
    return 1 if result.empty else 0


def us_gap(db: Path, folder: Path) -> int:
    """Compare with the newest month of US ads."""
    months = _us_months(folder)
    if not db.exists() or not months:
        missing_one = f"database at {db}" if not db.exists() else f"US ads in {folder}"
        print(f"no {missing_one}", file=sys.stderr)
        return 1
    try:
        saved = read_saved(months[-1])
        found = compare(clean_ads(db), saved.ads)
    except (StoreError, sqlite3.Error, UsDataError) as error:
        print(f"no comparison: {error}", file=sys.stderr)
        return 1
    print(
        f"US ads saved in {months[-1].name}: {len(saved.ads):,} listings, {saved.skipped:,} more "
        f"without a price or miles.\n{table(found)}"
    )
    return 0


def _us_months(folder: Path) -> list[Path]:
    """The months of US ads that finished, oldest first."""
    every = sorted(path for path in folder.glob("20??-??") if path.is_dir())
    months = [month for month in every if (month / FINISHED).exists()]
    if every and every[-1] not in months:
        print(
            f"the download of {every[-1].name} did not finish: run us-prices --live again",
            file=sys.stderr,
        )
    return months


def report() -> int:
    if not DATABASE.exists():
        print(f"no database at {DATABASE}: run car-market load first", file=sys.stderr)
        return 1
    try:
        print(f"{summary(clean_ads(DATABASE))}\n\n{history.summary(history.changes(DATABASE))}")
    except (StoreError, sqlite3.Error) as error:
        print(f"no report: {DATABASE}: {error}", file=sys.stderr)
        return 1
    return 0
