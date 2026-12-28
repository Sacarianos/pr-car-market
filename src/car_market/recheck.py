"""Find price changes and removed ads through the search results, and save the ads we lack.
Only ads that seem to have changed are opened. The database decides nothing here: it is filled
later from the saved pages, and only an ad's own page can mark it gone."""

import traceback
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from car_market.crawl import Page, Visitor, save_page, saved_ids, visit_ad
from car_market.search_page import SearchPageError, parse_search
from car_market.store import TIME_FORMAT, read_only

SEARCH_URL = (
    "https://www.clasificadosonline.com/UDTransListingADV.asp?Marca={make}&Key=&Modelo=0"
    "&RESPueblos=%25&TipoC=0&FromYear={low}&ToYear={high}&AccessM=0&LowPrice=0"
    "&HighPrice=999999999&IncPrecio=1&offset={offset}"
)
ADS_A_PAGE = 30
LIMIT = 3_000  # The site shows no more than this for one search.
MAX_UNREADABLE_IN_A_ROW = 5
MAX_ODD_IN_A_ROW = 10  # Ad pages that are neither an ad nor a removed one: maybe a block.
DAYS_BEFORE_ASKING_AGAIN = 7  # For an ad that isn't listed but is still there.


@dataclass(frozen=True)
class KnownAd:
    make_id: int
    make: str
    year: int
    price: int | None
    gone: bool
    asked_lately: bool  # A recheck opened it in the last days.


@dataclass
class RecheckResult:
    pages: int = 0  # Results pages read.
    unreadable: int = 0
    listed: set[int] = field(default_factory=set[int])
    other_price: int = 0
    missing: int = 0
    older: int = 0
    older_left: int = 0
    failed: int = 0
    problem: str | None = None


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
            try:
                _Run(visitor, folder, known, result, now, log).go(old_ads)
            finally:
                result.failed = visitor.failed
            if visitor.stopped:
                result.problem = f"stopped early: {visitor.stopped}"
    except Exception as error:  # A closed window or a full disk. What is saved still loads.
        log(traceback.format_exc())
        reason = (str(error).splitlines() or [""])[0]
        result.problem = f"stopped early: {type(error).__name__}: {reason}"
    return result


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
        self.unreadable_in_a_row = 0
        self.odd_in_a_row = 0
        self.opened: set[int] = set()

    def go(self, old_ads: int) -> None:
        makes: defaultdict[int, list[int]] = defaultdict(list)
        for ad_id, ad in self.known.items():
            makes[ad.make_id].append(ad_id)
        for make, ours in sorted(makes.items()):
            name = self.known[ours[0]].make
            prices: dict[int, int | None] = {}
            years = sorted(self.known[ad_id].year for ad_id in ours)
            newest = max(years[-1], self.now.year + 1)
            complete = self._read(make, name, 0, newest, years, prices)
            self.result.listed |= prices.keys()
            if self.visitor.stopped:
                return
            changed = [ad_id for ad_id in prices if self._other_price(ad_id, prices[ad_id])]
            # Until every page is read, an ad we didn't see may just be on another page.
            missing = [ad_id for ad_id in ours if self._missing(ad_id)] if complete else []
            self.log(
                f"{name}: {len(prices)} listed, {len(changed)} to open for their price, "
                + (f"{len(missing)} not listed" if complete else "not fully read")
            )
            self.result.other_price += self._open(changed, self.copies)[0]
            self.result.missing += self._open(missing, self.copies)[0]
            if self.visitor.stopped:
                return

        saved = saved_ids(self.folder)
        # A newer ad is left to the daily run, which starts from the newest one saved.
        older = sorted(
            (ad_id for ad_id in self.result.listed - saved if ad_id < max(saved, default=0)),
            reverse=True,
        )
        self.log(f"{len(older)} older ads were never saved. Opening up to {old_ads}")
        opened, self.result.older = self._open(older[:old_ads], self.folder)
        self.result.older_left = len(older) - opened

    def _read(
        self,
        make: int,
        name: str,
        low: int,
        high: int,
        years: list[int],
        prices: dict[int, int | None],
    ) -> bool:
        """Add every ad of a make between two years to `prices`. False if a page is lost."""
        offset = 0
        total = 1
        while offset < total:
            url = SEARCH_URL.format(make=make, low=low, high=high, offset=offset)
            where = f"{name} {low}-{high}, page {offset // ADS_A_PAGE + 1}"
            page = self.visitor.get(url, where)
            if page is None:
                return False
            # On disk before parsing, so a parser bug never costs us the page.
            save_page(self.searches / f"{make}-{low}-{high}-{offset}.html.gz", page.body)
            try:
                if page.status != 200:
                    raise SearchPageError(f"answered {page.status}")
                found = parse_search(page.body)
                if found.first != offset + 1:
                    raise SearchPageError(f"starts at ad {found.first} instead of {offset + 1}")
            except SearchPageError as error:
                self._unreadable(where, error)
                return False
            self.unreadable_in_a_row = 0
            self.result.pages += 1
            prices.update(found.prices)
            total = found.total
            if total >= LIMIT:
                return self._split(make, name, low, high, years, prices)
            offset += ADS_A_PAGE
        return True

    def _split(
        self,
        make: int,
        name: str,
        low: int,
        high: int,
        years: list[int],
        prices: dict[int, int | None],
    ) -> bool:
        """Search each half of the years by itself, with about as many of our ads in each."""
        if low == high:
            self.visitor.stopped = f"{name} {low} is over the site's limit of {LIMIT:,} ads"
            return False
        ours = [year for year in years if low <= year <= high]
        if not ours:
            middle = (low + high) // 2
        elif ours[0] < ours[-1]:
            middle = min(ours[len(ours) // 2], max(year for year in ours if year < ours[-1]))
        else:  # All of ours are from one year. Cut right before it, or right after.
            middle = max(low, ours[0] - 1)
        first = self._read(make, name, low, middle, years, prices)
        if self.visitor.stopped:
            return False
        return self._read(make, name, middle + 1, high, years, prices) and first

    def _unreadable(self, where: str, error: SearchPageError) -> None:
        self.result.unreadable += 1
        self.unreadable_in_a_row += 1
        self.log(f"{where}: {error}")
        if self.unreadable_in_a_row == MAX_UNREADABLE_IN_A_ROW:
            self.visitor.stopped = (
                f"{MAX_UNREADABLE_IN_A_ROW} results pages in a row can't be read, ending at "
                f"{where}: the site may be blocking or have changed"
            )

    def _other_price(self, ad_id: int, price: int | None) -> bool:
        ad = self.known.get(ad_id)
        if ad is None or ad_id in self.opened:
            return False
        if ad.gone or price is None:  # Back, or without its price, as far as the list shows.
            return (ad.gone or ad.price is not None) and not ad.asked_lately
        return price != ad.price

    def _missing(self, ad_id: int) -> bool:
        ad = self.known[ad_id]
        listed = ad_id in self.result.listed
        return not (listed or ad.gone or ad.asked_lately or ad_id in self.opened)

    def _open(self, ids: list[int], folder: Path) -> tuple[int, int]:
        """Save the page of each ad. Returns how many it opened, and how many were there."""
        opened = there = 0
        for ad_id in ids:
            visit = None if self.visitor.stopped else visit_ad(self.visitor, folder, ad_id)
            if visit is None:
                break
            self.opened.add(ad_id)
            opened += 1
            if visit.problem is None or visit.removed:
                there += visit.problem is None
                self.odd_in_a_row = 0
                continue
            self.odd_in_a_row += 1
            if self.odd_in_a_row == MAX_ODD_IN_A_ROW:
                self.visitor.stopped = (
                    f"{MAX_ODD_IN_A_ROW} pages in a row were neither an ad nor a removed one, "
                    f"ending at ad {ad_id}: the site may be blocking or have changed"
                )
        return opened, there


def _known_ads(db: Path, now: datetime) -> dict[int, KnownAd]:
    lately = (now - timedelta(days=DAYS_BEFORE_ASKING_AGAIN)).strftime(TIME_FORMAT)
    query = """
        SELECT ad_id, make_id, make, year, price,
            EXISTS (SELECT 1 FROM gone WHERE gone.ad_id = ads.ad_id AND back_at IS NULL),
            (SELECT count(*) > 1 AND max(saved_at) >= ? FROM pages WHERE pages.ad_id = ads.ad_id)
        FROM ads ORDER BY ad_id
    """
    with read_only(db) as connection:
        rows = connection.execute(query, (lately,)).fetchall()
    return {
        row[0]: KnownAd(*row[1:5], gone=bool(row[5]), asked_lately=bool(row[6])) for row in rows
    }
