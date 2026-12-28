"""Collect the ads since the last run. The crawl rules are in `crawl` and stay the same here."""

import base64
import gzip
import re
import subprocess
import traceback
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

from car_market.crawl import MAX_MISSES_IN_A_ROW, CrawlResult, Page, crawl

IDS_A_DAY = 620  # How fast the site's ids went up in December 2026.
MOST_IDS = 30 * IDS_A_DAY

# 3,995 of the first 4,019 pages without an ad say this. The rest can fill a tenth of the end.
MISSING_AD = b"Anuncio no disponible"
MOST_ODD_PAGES = MAX_MISSES_IN_A_ROW // 10

# Windows PowerShell can show a notification, and its own name is one Windows already knows.
POPUP = """
$ErrorActionPreference = 'Stop'
$text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{text}'))
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI, ContentType=WindowsRuntime]
$kind = [Windows.UI.Notifications.ToastTemplateType]::ToastText02
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent($kind)
$lines = $xml.GetElementsByTagName('text')
$null = $lines.Item(0).AppendChild($xml.CreateTextNode('Car market: daily run'))
$null = $lines.Item(1).AppendChild($xml.CreateTextNode($text))
$app = '{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app)
$notifier.Show([Windows.UI.Notifications.ToastNotification]::new($xml))
$setting = $notifier.Setting
if ($setting -ne 'Enabled') {{ throw "Windows notifications are off: $setting" }}
"""


@dataclass(frozen=True)
class DailyResult:
    found: int
    gaps_filled: int  # Found this time, below the newest ad of the last run.
    failed: int
    problem: str | None


def newest_ad(folder: Path) -> int | None:
    return max(_saved(folder), default=None)


def collect(
    open_browser: Callable[[], AbstractContextManager[Callable[[str], Page | None]]],
    folder: Path,
    newest: int,
    *,
    start: int | None = None,
    sleep: Callable[[float], object],
    log: Callable[[str], object],
) -> DailyResult:
    """Retry the gaps of the last day, then go on until 100 ids in a row aren't ads.
    A `start` of your own passes an ad that fails every time."""
    before = _saved(folder)
    start = newest - IDS_A_DAY if start is None else start
    result = CrawlResult()
    problem = None
    last: int | None = None

    try:
        with open_browser() as fetch:

            def noting_the_id(url: str) -> Page | None:
                nonlocal last
                last = int(url.rpartition("=")[2])
                return fetch(url)

            crawl(
                noting_the_id,
                folder,
                start=start,
                count=MOST_IDS,
                sleep=sleep,
                log=log,
                result=result,
            )
    except Exception as error:  # A closed window or a full disk. What is saved still loads.
        log(traceback.format_exc())
        reason = (str(error).splitlines() or [""])[0]
        where = "before the first ad" if last is None else f"at ad {last}"
        problem = f"stopped early: {type(error).__name__}: {reason}, {where}"

    found = _saved(folder) - before
    if problem is None and not result.reached_end:
        left = f"more ads are left after ad {start + MOST_IDS - 1}. Run it again"
        problem = f"stopped early: {result.stopped or left}"
    elif problem is None and last is not None and (odd := _odd_pages(folder, last)):
        problem = (
            f"{odd} of the last {MAX_MISSES_IN_A_ROW} pages, up to ad {last}, are not the site's "
            "usual missing ad page: it may be blocking or have changed"
        )
    elif problem is None and not any(ad_id > newest for ad_id in found):
        problem = f"no new ads after ad {newest}"
    gaps = sum(ad_id < newest for ad_id in found)
    return DailyResult(len(found), gaps, result.failed, problem)


def notify(text: str) -> str | None:
    """Show a Windows notification from WSL. Returns why it couldn't, if so."""
    script = POPUP.format(text=base64.b64encode(text.encode()).decode())
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return str(error)
    return (done.stderr.strip() or f"exit {done.returncode}") if done.returncode else None


def _odd_pages(folder: Path, last: int) -> int:
    """How many of the misses that ended the run don't say the ad is missing. 0 for a few."""
    ending = range(last - MAX_MISSES_IN_A_ROW + 1, last + 1)
    pages = (folder / "not_ads" / f"{ad_id}.html.gz" for ad_id in ending)
    odd = sum(MISSING_AD not in gzip.decompress(page.read_bytes()) for page in pages)
    return odd if odd > MOST_ODD_PAGES else 0


def _saved(folder: Path) -> set[int]:
    """Ids of the saved ads. Pages in `not_ads` are gaps."""
    names = (re.fullmatch(r"([1-9][0-9]{0,11})\.html\.gz", path.name) for path in folder.glob("*"))
    return {int(name[1]) for name in names if name}
