"""Walk ad ids one at a time and save each page. The crawl rules live here."""

import fcntl
import gzip
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from car_market.ad_page import AdPageError, RemovedAdError, parse_ad

AD_URL = "https://www.clasificadosonline.com/UDTransDetail.asp?AutoNumAnuncio="
SECONDS_BETWEEN_REQUESTS = 2
FIRST_BACKOFF_SECONDS = 10
MAX_FAILURES_IN_A_ROW = 5
MAX_MISSES_IN_A_ROW = 100
REDIRECTS = {301, 302, 303, 307, 308}  # Counted as misses and never followed.


@dataclass(frozen=True)
class Page:
    status: int
    body: bytes


@dataclass
class CrawlResult:
    saved: int = 0
    skipped: int = 0  # Already on disk from an earlier run.
    missed: int = 0  # The site answered, but not with this ad.
    failed: int = 0  # Timeouts, 429s, and 5xx, counting each retry.
    stopped: str | None = None  # Why the run ended early.
    reached_end: bool = False  # It stopped because there seem to be no more ads.


@dataclass(frozen=True)
class Visit:
    problem: str | None  # Why the page isn't this ad, if so.
    removed: bool = False  # The site says the ad isn't available.
    price: int | None = None  # On the ad's own page.


@contextmanager
def one_at_a_time(lock: Path) -> Generator[bool]:
    """Whether no other run is going. Linux drops the lock when a run ends, even in a crash."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


class Visitor:
    """Asks for one page at a time, with the delay, the retries, and the stops every run needs.
    Use one for a whole run, so the delay holds between any two requests."""

    def __init__(
        self,
        fetch: Callable[[str], Page | None],
        sleep: Callable[[float], object],
        log: Callable[[str], object],
    ) -> None:
        self.failed = 0
        self.stopped: str | None = None
        self.log = log
        self._fetch = fetch
        self._sleep = sleep
        self._wait = 0

    def get(self, url: str, name: str) -> Page | None:
        """The page, or None when the run has to stop. `stopped` says why."""
        failures = 0
        while True:
            if self._wait:
                self._sleep(self._wait)
            page = self._fetch(url)
            if page is not None and page.status != 429 and page.status < 500:
                self._wait = SECONDS_BETWEEN_REQUESTS
                break
            failures += 1
            self.failed += 1
            self.log(f"{name}: {'timeout' if page is None else page.status}")
            if failures == MAX_FAILURES_IN_A_ROW:
                self.stopped = f"{failures} failures in a row at {name}"
                return None
            self._wait = FIRST_BACKOFF_SECONDS * 2 ** (failures - 1)

        if page.status not in {200, 404, 410} | REDIRECTS:
            self.stopped = f"the site answered {page.status} at {name}"
            return None
        return page


def crawl(
    fetch: Callable[[str], Page | None],
    folder: Path,
    *,
    start: int,
    count: int,
    sleep: Callable[[float], object],
    log: Callable[[str], object] = lambda _: None,
    result: CrawlResult | None = None,
) -> CrawlResult:
    """Save ads `start` to `start + count - 1`. `fetch` returns None on a timeout.
    Pass a `result` to keep its counts when `fetch` raises."""
    result = CrawlResult() if result is None else result
    visitor = Visitor(fetch, sleep, log)
    misses = 0
    for ad_id in range(start, start + count):
        if (folder / f"{ad_id}.html.gz").exists():
            result.skipped += 1
            misses = 0
            continue
        try:
            visit = visit_ad(visitor, folder, ad_id)
        finally:
            result.failed = visitor.failed
        if visit is None:
            result.stopped = visitor.stopped
            return result
        if visit.problem is None:
            result.saved += 1
            misses = 0
            continue
        result.missed += 1
        misses += 1
        if misses == MAX_MISSES_IN_A_ROW:
            result.stopped = f"{misses} misses in a row, ending at ad {ad_id}"
            result.reached_end = True
            return result
    return result


def visit_ad(visitor: Visitor, folder: Path, ad_id: int) -> Visit | None:
    """Save the page of one ad in `folder`, or in its `not_ads` when it isn't this ad.
    None when the run has to stop."""
    page = visitor.get(f"{AD_URL}{ad_id}", f"ad {ad_id}")
    if page is None:
        return None
    # On disk before parsing, so a parser bug never costs us the page.
    target = folder / f"{ad_id}.html.gz"
    unchecked = folder / "not_ads" / target.name
    save_page(unchecked, page.body)
    visit = check_page(page, ad_id)
    if visit.problem is None:
        unchecked.replace(target)
    visitor.log(f"{ad_id}: {visit.problem or 'saved'}")
    return visit


def check_page(page: Page, ad_id: int) -> Visit:
    """Whether a page is this ad, says this ad was removed, or neither."""
    if page.status != 200:
        return Visit(f"answered {page.status}")
    try:
        found = parse_ad(page.body)
    except RemovedAdError as error:
        if error.ad_id != ad_id:
            return Visit(f"removed page names ad {error.ad_id}")
        return Visit(str(error), removed=True)
    except AdPageError as error:
        return Visit(str(error))
    if found.ad_id != ad_id:
        return Visit(f"got ad {found.ad_id} instead")
    return Visit(None, price=found.price)


def saved_ids(folder: Path) -> set[int]:
    """Ids of the saved ads. Pages in `not_ads` are gaps, and `rechecks` holds newer copies."""
    names = (re.fullmatch(r"([1-9][0-9]{0,11})\.html\.gz", path.name) for path in folder.glob("*"))
    return {int(name[1]) for name in names if name}


def save_page(target: Path, body: bytes) -> None:
    """Write under another name first, so a crash never leaves half a page behind."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    partial.write_bytes(gzip.compress(body))
    partial.replace(target)
