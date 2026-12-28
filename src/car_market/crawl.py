"""Walk ad ids one at a time and save each page. The crawl rules live here."""

import gzip
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from car_market.ad_page import AdPageError, parse_ad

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
    not_ads = folder / "not_ads"
    not_ads.mkdir(parents=True, exist_ok=True)
    misses = 0
    wait = 0
    for ad_id in range(start, start + count):
        target = folder / f"{ad_id}.html.gz"
        if target.exists():
            result.skipped += 1
            misses = 0
            continue

        failures = 0
        while True:
            if wait:
                sleep(wait)
            page = fetch(f"{AD_URL}{ad_id}")
            if page is not None and page.status != 429 and page.status < 500:
                wait = SECONDS_BETWEEN_REQUESTS
                break
            failures += 1
            result.failed += 1
            log(f"{ad_id}: {'timeout' if page is None else page.status}")
            if failures == MAX_FAILURES_IN_A_ROW:
                result.stopped = f"{failures} failures in a row at ad {ad_id}"
                return result
            wait = FIRST_BACKOFF_SECONDS * 2 ** (failures - 1)

        if page.status not in {200, 404, 410} | REDIRECTS:
            result.stopped = f"the site answered {page.status} at ad {ad_id}"
            return result

        # On disk before parsing, so a parser bug never costs us the page.
        unchecked = not_ads / target.name
        _save(unchecked, page.body)
        problem = _why_not_this_ad(page, ad_id)
        if problem is None:
            unchecked.replace(target)
            result.saved += 1
            misses = 0
            log(f"{ad_id}: saved")
            continue
        result.missed += 1
        misses += 1
        log(f"{ad_id}: {problem}")
        if misses == MAX_MISSES_IN_A_ROW:
            result.stopped = f"{misses} misses in a row, ending at ad {ad_id}"
            result.reached_end = True
            return result
    return result


def _why_not_this_ad(page: Page, ad_id: int) -> str | None:
    if page.status != 200:
        return f"answered {page.status}"
    try:
        found = parse_ad(page.body).ad_id
    except AdPageError as error:
        return str(error)
    return None if found == ad_id else f"got ad {found} instead"


def _save(target: Path, body: bytes) -> None:
    """Write under another name first, so a crash never leaves half a page behind."""
    partial = target.with_suffix(".partial")
    partial.write_bytes(gzip.compress(body))
    partial.replace(target)
