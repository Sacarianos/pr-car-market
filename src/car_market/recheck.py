"""Find price changes and removed ads through the search results, and save the ads we lack.
Only ads that seem to have changed are opened. The database decides nothing here: it is filled
later from the saved pages, and only an ad's own page can mark it gone."""

import gzip
import traceback
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from car_market.crawl import Page, Visitor, check_page, save_page, saved_ids, visit_ad
from car_market.search_page import (
    EmptySearchError,
    NoAdsError,
    SearchPage,
    SearchPageError,
    parse_search,
)
from car_market.store import TIME_FORMAT, PageError, page_time, read_only

SEARCH_URL = (
    "https://www.clasificadosonline.com/UDTransListingADV.asp?Marca={make}&Key=&Modelo=0"
    "&RESPueblos=%25&TipoC=0&FromYear={low}&ToYear={high}&AccessM=0&LowPrice=0"
    "&HighPrice=999999999&IncPrecio=1&offset={offset}"
)
ADS_A_PAGE = 30
LIMIT = 3_000  # The site shows no more than this for one search.
MAX_UNREADABLE_IN_A_ROW = 5
MAX_ODD_IN_A_ROW = 10  # Ad pages that are neither an ad nor a removed one: maybe a block.
MOST_TO_TRY_AGAIN = 5  # Ads whose page could not be read before.
MOST_TO_PROVE_EMPTY = 10  # Ads to open when a search shows none, to see if they are all gone.
MOST_TO_OPEN = 3_000  # Ads in one run, of every kind. About 2.5 hours.
MOST_RESULTS_PAGES = 3_000  # In one run. We expect about half of it.
PRICES_TO_CONFIRM = 5  # Ads to open when most of a make's prices look different.
FEWEST_PRICES_TO_JUDGE = 20  # With fewer ads in a make, half of them can really change price.
DAYS_BEFORE_ASKING_AGAIN = 5  # So every second run asks again, with one every 3 days.


@dataclass(frozen=True)
class KnownAd:
    make_id: int
    make: str
    year: int
    price: int | None
    gone: bool
    asked_lately: bool  # A recheck opened it in the last days.
    last_loaded: str  # When we saved the newest page of it we could read.


@dataclass
class Opened:
    total: int = 0
    there: int = 0
    removed: int = 0
    prices: dict[int, int | None] = field(default_factory=dict[int, int | None])

    @property
    def odd(self) -> int:
        """Pages that are neither the ad nor a removed one."""
        return self.total - self.there - self.removed


@dataclass
class RecheckResult:
    pages: int = 0  # Results pages read.
    unreadable: int = 0
    unproven: int = 0  # Searches with no ads, where none of our ads can prove it.
    over_limit: list[str] = field(default_factory=list[str])  # A make and year we can't split.
    listed: set[int] = field(default_factory=set[int])
    other_price: int = 0
    missing: int = 0
    # Changed or missing ads past the most to open in one run.
    not_opened: set[int] = field(default_factory=set[int])
    odd: int = 0  # Opened ads whose page could not be read.
    newly_odd: int = 0  # The ones of ours that opened well before.
    held_back: int = 0  # Changed or missing ads that failed before, not tried in this run.
    older: int = 0
    older_left: int | None = None  # None when the run ended before counting them.
    failed: int = 0
    problem: str | None = None
    finished: bool = False  # It got to its end, with or without a problem to tell.


def recheck(
    open_browser: Callable[[], AbstractContextManager[Callable[[str], Page | None]]],
    folder: Path,
    db: Path,
    *,
    old_ads: int,
    now: datetime,
    sleep: Callable[[float], object],
    log: Callable[[str], object],
) -> RecheckResult:
    """Read the results of every make we know, then open what changed, then up to `old_ads`
    ads that were never saved. Pages go to `rechecks` in `folder`, one folder for each run."""
    known = _known_ads(db, now)
    result = RecheckResult()
    if not known:
        result.problem = "no loaded ads to recheck"
        return result
    try:
        with open_browser() as fetch:
            visitor = Visitor(fetch, sleep, log)
            this_run = _Run(visitor, folder, known, result, now, log)
            try:
                this_run.go(old_ads)
            finally:
                result.failed = visitor.failed
                result.held_back = len(this_run.again - this_run.opened)
            if visitor.stopped:
                result.problem = f"stopped early: {visitor.stopped}"
            else:
                result.problem = not_whole(result)
                result.finished = True
    except Exception as error:  # A closed window or a full disk. What is saved still loads.
        log(traceback.format_exc())
        reason = (str(error).splitlines() or [""])[0]
        result.problem = f"stopped early: {type(error).__name__}: {reason}"
    return result


def not_whole(result: RecheckResult) -> str | None:
    """What a run that got to its end could not check."""
    problems: list[str] = []
    if full := result.over_limit:
        more = f" and {len(full) - 3} more" if len(full) > 3 else ""
        verb = "is" if len(full) == 1 else "are"
        problems.append(
            f"{', '.join(full[:3])}{more} {verb} over the site's limit of {LIMIT:,} ads"
        )
    if result.unreadable:
        problems.append(
            f"{result.unreadable} results pages could not be read. "
            "See the terminal or data/update.log"
        )
    if result.newly_odd:
        problems.append(
            f"{result.newly_odd} of our ads opened to a page we could not read. "
            "See the terminal or data/update.log"
        )
    if result.not_opened:
        problems.append(
            f"{len(result.not_opened):,} changed or missing ads were left, because one run opens "
            f"{MOST_TO_OPEN:,} at most. Run it again within {DAYS_BEFORE_ASKING_AGAIN} days"
        )
    return ". ".join(problems) or None


class _Run:
    def __init__(
        self,
        visitor: Visitor,
        folder: Path,
        known: dict[int, KnownAd],
        result: RecheckResult,
        now: datetime,
        log: Callable[[str], object],
    ) -> None:
        name = now.strftime("%Y-%m-%dT%H%M%SZ")
        self.visitor = visitor
        self.folder = folder
        self.copies = folder / "rechecks" / name
        self.searches = folder.parent / "searches" / name
        self.known = known
        self.result = result
        self.now = now
        self.log = log
        self.searches_made = 0
        self.unreadable_in_a_row = 0
        self.odd_in_a_row = 0
        self.opened: set[int] = set()
        self.failed_before = _failed_before(folder, known)
        self.again: set[int] = set()  # The ones of them that this run has a reason to open.

    def go(self, old_ads: int) -> None:
        makes: defaultdict[int, list[int]] = defaultdict(list)
        for ad_id, ad in self.known.items():
            makes[ad.make_id].append(ad_id)
        for make, ours in sorted(makes.items()):
            name = self.known[ours[0]].make
            prices: dict[int, int | None] = {}
            newest = max(self.now.year + 1, *(self.known[ad_id].year for ad_id in ours))
            years = self._read(make, name, 0, newest, prices)
            complete = len(years) == newest + 1
            self.result.listed |= prices.keys()
            if self.visitor.stopped:
                return
            changed = [ad_id for ad_id in prices if self._other_price(ad_id, prices[ad_id])]
            # In other years, an ad we didn't see may just be on a page we didn't read.
            missing = [
                ad_id for ad_id in ours if self.known[ad_id].year in years and self._missing(ad_id)
            ]
            self.log(
                f"{name}: {len(prices)} listed, {len(changed)} to open for their price, "
                f"{'' if complete else 'not fully read, '}{len(missing)} not listed"
            )
            if self._too_many_changed(name, prices):
                return
            self.result.other_price += self._open_ours(changed).total
            self.result.missing += self._open_ours(missing).total
            if self.visitor.stopped:
                return

        saved = saved_ids(self.folder)
        # A newer ad is left to the daily run, which starts from the newest one saved.
        # One of ours may be in `not_ads` only, loaded from there after a parser fix.
        never_saved = self.result.listed - saved - self.known.keys()
        older = {ad_id for ad_id in never_saved if ad_id < max(saved, default=0)}
        not_ads = {
            ad_id: page
            for ad_id in older
            if (page := self.folder / "not_ads" / f"{ad_id}.html.gz").exists()
        }
        # `load` reads these again after a parser fix, so trying them is only for a page that was
        # bad that day. A few a run, the longest ago first, or they would block all the others.
        tried = {
            ad_id: page.stat().st_mtime
            for ad_id, page in not_ads.items()
            if not _says_removed(page, ad_id)
        }
        self.log(
            f"{len(older)} older ads were never saved, and {len(tried)} of them could not be read "
            f"before. Opening up to {old_ads}"
        )
        to_fill = sorted(older - tried.keys(), key=lambda ad_id: (ad_id in not_ads, -ad_id))
        to_fill = to_fill[:old_ads]
        opened = self._open(to_fill, self.folder)
        self.result.older = opened.there
        self.result.older_left = len(older) - opened.total
        older_again = sorted(tried, key=lambda ad_id: tried[ad_id])[: old_ads - len(to_fill)]
        again = {ad_id: tried[ad_id] for ad_id in older_again}
        again |= {ad_id: self.failed_before[ad_id] for ad_id in self.again}
        for ad_id in sorted(again, key=lambda ad_id: again[ad_id])[:MOST_TO_TRY_AGAIN]:
            if ad_id in self.known:
                self._open([ad_id], self.copies)
                continue
            opened = self._open([ad_id], self.folder)
            self.result.older += opened.there
            self.result.older_left -= opened.total

    def _read(
        self,
        make: int,
        name: str,
        low: int,
        high: int,
        prices: dict[int, int | None],
    ) -> set[int]:
        """Add every ad of a make between two years to `prices`. Returns the years read whole."""
        years = set(range(low, high + 1))
        offset = 0
        total = 1
        while offset < total:
            where = f"{name} {low}-{high}, page {offset // ADS_A_PAGE + 1}"
            try:
                priced = any(price is not None for price in prices.values())
                found = self._results(make, low, high, offset, where, priced_before=priced)
                if found is None:
                    return set()
            except SearchPageError as error:
                if offset == 0:
                    whole = self._no_results(make, low, high, where, error)
                else:
                    whole = self._ended(make, low, high, offset, where, error)
                return years if whole else set()
            self.unreadable_in_a_row = 0
            prices.update(found.prices)
            total = found.total
            if total >= LIMIT:
                return self._split(make, name, low, high, prices)
            offset += ADS_A_PAGE
        return years

    def _results(
        self,
        make: int,
        low: int,
        high: int,
        offset: int,
        where: str,
        copy: str = "",
        *,
        priced_before: bool = False,
    ) -> SearchPage | None:
        """One page of results, or None when the run has to stop."""
        if self.searches_made == MOST_RESULTS_PAGES:
            self.visitor.stopped = (
                f"{MOST_RESULTS_PAGES:,} results pages are the most for one run, ending at {where}"
            )
            return None
        self.searches_made += 1
        url = SEARCH_URL.format(make=make, low=low, high=high, offset=offset)
        page = self.visitor.get(url, where)
        if page is None:
            return None
        # On disk before parsing, so a parser bug never costs us the page.
        save_page(self.searches / f"{make}-{low}-{high}-{offset}{copy}.html.gz", page.body)
        if page.status != 200:
            raise SearchPageError(f"answered {page.status}")
        try:
            found = parse_search(page.body, priced_before=priced_before)
        except SearchPageError:
            raise
        except Exception as error:  # A parser bug costs this page, not the whole run.
            crash = f"the parser crashed: {type(error).__name__}: {error}"
            raise SearchPageError(crash) from error
        if found.first != offset + 1:
            raise SearchPageError(f"starts at ad {found.first} instead of {offset + 1}")
        self.result.pages += 1
        for warning in found.warnings:
            self.log(f"{where}: {warning}")
        return found

    def _ended(
        self, make: int, low: int, high: int, offset: int, where: str, error: SearchPageError
    ) -> bool:
        """Whether a later page failed only because ads were removed since the first one."""
        try:
            first = self._results(make, low, high, 0, f"{where}, first page again", "-again")
        except SearchPageError:
            first = None
        if self.visitor.stopped:
            return False
        if first is not None and first.total <= offset:
            return True
        self._unreadable(where, error)
        return False

    def _split(
        self,
        make: int,
        name: str,
        low: int,
        high: int,
        prices: dict[int, int | None],
    ) -> set[int]:
        """Search each half of the years by itself, with about as many of our ads in each."""
        if low == high:
            self.result.over_limit.append(f"{name} {low}")
            return set()
        ours = sorted(
            ad.year for ad in self.known.values() if ad.make_id == make and low <= ad.year <= high
        )
        if not ours:
            middle = (low + high) // 2
        elif ours[0] < ours[-1]:
            middle = min(ours[len(ours) // 2], max(year for year in ours if year < ours[-1]))
        else:  # All of ours are from one year. Cut right before it, or right after.
            middle = max(low, ours[0] - 1)
        early: dict[int, int | None] = {}
        late: dict[int, int | None] = {}
        years = self._read(make, name, low, middle, early)
        if not self.visitor.stopped:
            years |= self._read(make, name, middle + 1, high, late)
        prices |= early | late
        # An ad has one year. Without this, every single year since 0 would be asked for.
        both = len(early.keys() & late.keys())
        if not self.visitor.stopped and both * 2 > min(len(early), len(late)):
            self.visitor.stopped = (
                f"{name} {low}-{high} shows the same ads for different years: "
                "the site may have changed its search"
            )
        return set() if self.visitor.stopped else years

    def _no_results(
        self, make: int, low: int, high: int, where: str, error: SearchPageError
    ) -> bool:
        """A first page that can't be read. If it shows no ads and every ad we have there turns
        out to be gone, the search is just empty, and True. So is one where the site counts zero ads
        and ours open well. With none of ours there, a block would look the same, so it is counted
        as not proven."""
        ours = {
            ad_id: ad
            for ad_id, ad in self.known.items()
            if ad.make_id == make and low <= ad.year <= high and not ad.gone
        }
        if not isinstance(error, NoAdsError) or len(ours) > MOST_TO_PROVE_EMPTY:
            self._unreadable(where, error)
            return False
        if not ours:
            self.result.unproven += 1
            self.log(f"{where}: {error}, and we have none there to check that with")
            return False
        can_tell = [ad_id for ad_id in ours if ad_id not in self.failed_before]
        due = [ad_id for ad_id in ours if not ours[ad_id].asked_lately]
        # With none due, open one anyway: only an ad that opens tells this from a block.
        opened = self._open_ours(due if set(due) & set(can_tell) else [*due, *can_tell[:1]])
        self.result.missing += opened.total
        if self.visitor.stopped:
            return False
        if opened.removed == len(ours):
            self.log(f"{where}: no ads, and ours are all gone")
            return True
        # Pages of ads still open, so this is no sign of a block.
        normal = opened.total > 0 and opened.odd == 0
        if normal and isinstance(error, EmptySearchError):
            self.log(f"{where}: {error}, but ours are still up")
            return True
        self._unreadable(where, error, maybe_blocked=not normal)
        return False

    def _unreadable(
        self, where: str, error: SearchPageError, *, maybe_blocked: bool = True
    ) -> None:
        self.result.unreadable += 1
        self.log(f"{where}: {error}")
        if not maybe_blocked:
            return
        self.unreadable_in_a_row += 1
        if self.unreadable_in_a_row == MAX_UNREADABLE_IN_A_ROW:
            self.visitor.stopped = (
                f"{MAX_UNREADABLE_IN_A_ROW} results pages in a row can't be read, ending at "
                f"{where}: the site may be blocking or have changed"
            )

    def _other_price(self, ad_id: int, price: int | None) -> bool:
        ad = self.known.get(ad_id)
        if ad is None or ad.asked_lately or ad_id in self.opened:
            return False
        return ad.gone or price != ad.price  # A gone ad that is listed may be back.

    def _too_many_changed(self, name: str, prices: dict[int, int | None]) -> bool:
        """Stop when most prices look different, unless the ads' own pages say the same: it is
        more likely a new page design than new prices."""
        judged = [
            ad_id
            for ad_id in prices
            if (ad := self.known.get(ad_id)) and not ad.gone and not ad.asked_lately
        ]
        different = [ad_id for ad_id in judged if self.known[ad_id].price != prices[ad_id]]
        if len(judged) < FEWEST_PRICES_TO_JUDGE or len(different) * 2 <= len(judged):
            return False
        if len(self.opened) >= MOST_TO_OPEN:  # Nothing more will be opened, so no harm.
            return False
        sample = [ad_id for ad_id in different if ad_id not in self.failed_before]
        opened = self._open_ours(sample[:PRICES_TO_CONFIRM])
        self.result.other_price += opened.total
        if self.visitor.stopped:
            return True
        confirmed = sum(
            price is not None and price == prices[ad_id] for ad_id, price in opened.prices.items()
        )
        if confirmed * 2 > opened.total:
            return False
        self.visitor.stopped = (
            f"{len(different)} of {len(judged)} prices look different for {name}: "
            "the site may have changed how it shows them"
        )
        return True

    def _missing(self, ad_id: int) -> bool:
        ad = self.known[ad_id]
        listed = ad_id in self.result.listed
        return not (listed or ad.gone or ad.asked_lately or ad_id in self.opened)

    def _open_ours(self, ids: list[int]) -> Opened:
        """Save a new copy of ads we already have. The ones that failed before wait for the end,
        or enough of them would stop every run at the same place."""
        self.again |= {ad_id for ad_id in ids if ad_id in self.failed_before}
        ids = [ad_id for ad_id in ids if ad_id not in self.failed_before.keys() | self.opened]
        opened = self._open(ids, self.copies)
        self.result.newly_odd += opened.odd
        if not self.visitor.stopped:
            self.result.not_opened |= set(ids) - self.opened
        return opened

    def _open(self, ids: list[int], folder: Path) -> Opened:
        """Save the page of each ad, until the run has opened as many as it may."""
        opened = Opened()
        for ad_id in ids[: MOST_TO_OPEN - len(self.opened)]:
            visit = None if self.visitor.stopped else visit_ad(self.visitor, folder, ad_id)
            if visit is None:
                break
            self.opened.add(ad_id)
            opened.total += 1
            opened.there += visit.problem is None
            opened.removed += visit.removed
            opened.prices[ad_id] = visit.price
            if visit.problem is None or visit.removed:
                self.odd_in_a_row = 0
                continue
            self.odd_in_a_row += 1
            if self.odd_in_a_row == MAX_ODD_IN_A_ROW:
                self.visitor.stopped = (
                    f"{MAX_ODD_IN_A_ROW} pages in a row were neither an ad nor a removed one, "
                    f"ending at ad {ad_id}: the site may be blocking or have changed"
                )
        self.result.odd += opened.odd
        return opened


def _says_removed(path: Path, ad_id: int) -> bool:
    """Whether a saved page says this very ad was removed. False when it can't be read."""
    try:
        return check_page(Page(200, gzip.decompress(path.read_bytes())), ad_id).removed
    except Exception:
        return False


def _failed_before(folder: Path, known: dict[int, KnownAd]) -> dict[int, float]:
    """When we last tried the ads whose newest copy could not be read."""
    failed: dict[int, float] = {}
    for path in (folder / "rechecks").glob("*/not_ads/*.html.gz"):
        ad = known.get(int(name)) if (name := path.name.partition(".")[0]).isdecimal() else None
        try:
            # `load` takes a removed page too, so only one it could not read is newer than its last.
            if ad is None or page_time(path) <= ad.last_loaded:
                continue
        except PageError:  # Not a page we saved.
            continue
        failed[int(name)] = max(failed.get(int(name), 0), path.stat().st_mtime)
    return failed


def _known_ads(db: Path, now: datetime) -> dict[int, KnownAd]:
    lately = (now - timedelta(days=DAYS_BEFORE_ASKING_AGAIN)).strftime(TIME_FORMAT)
    query = """
        SELECT ad_id, make_id, make, year, price,
            EXISTS (SELECT 1 FROM gone WHERE gone.ad_id = ads.ad_id AND back_at IS NULL),
            (SELECT count(*) > 1 AND max(saved_at) >= ? FROM pages WHERE pages.ad_id = ads.ad_id),
            (SELECT max(saved_at) FROM pages WHERE pages.ad_id = ads.ad_id)
        FROM ads ORDER BY ad_id
    """
    with read_only(db) as connection:
        rows = connection.execute(query, (lately,)).fetchall()
    return {
        row[0]: KnownAd(*row[1:5], gone=bool(row[5]), asked_lately=bool(row[6]), last_loaded=row[7])
        for row in rows
    }
