"""Download US listings from Auto.dev and save every answer. An answer that is saved is never asked
for again. The free plan has 1,000 calls a month."""

import hashlib
import json
import re
import threading
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO, Any, cast
from urllib.parse import urlencode

from car_market.clean import CleanAd
from car_market.us_gap import FEWEST_LOCAL, comparable, matched_cars

ADDRESS = "https://api.auto.dev/listings"
KEY_FILE = Path.home() / ".config" / "car-market" / "auto-dev.key"
PAGE_SIZE = 20  # The most on the free plan.
MOST_CALLS = 550  # In one run.
CALLS_TO_KEEP = 50  # Stop before the plan has fewer left.
YEARS_A_QUERY = 4
FEWEST_FOR_A_QUERY = 3  # Local ads that a query can help.
FEWEST_FOR_A_SECOND_PAGE = 25
SMALL_MODEL = 30  # Under this many local ads, each counts: every version gets two pages.
NEWEST_YEAR = 2027
TRIES = 3
SECONDS_FOR_AN_ANSWER = 40  # The whole of it, headers and body.
# The file a month gets when its download got to the end, with the day of its first answer.
FINISHED = "finished"


class UsDownloadError(Exception):
    """The download stopped. What it saved is kept."""


@dataclass(frozen=True)
class Query:
    make: str
    model: str  # A comma between two names.
    trims: str
    years: str
    page: int

    def __str__(self) -> str:
        page = f", page {self.page}" if self.page > 1 else ""
        return f"{self.make} {self.model} {self.trims} {self.years}{page}"

    def address(self) -> str:
        return f"{ADDRESS}?" + urlencode(
            {
                "vehicle.make": self.make,
                "vehicle.model": self.model,
                "vehicle.trim": self.trims,
                "vehicle.year": self.years,
                "retailListing.used": "true",
                "limit": PAGE_SIZE,
                "page": self.page,
                "includes": "total",
            }
        )

    def file_name(self) -> str:
        words = re.sub(r"\W+", "_", f"{self.make} {self.model} {self.trims}")[:60]
        mark = hashlib.sha256(self.address().encode()).hexdigest()[:8]
        return f"{words}_{self.years}_{self.page}_{mark}.json"


@dataclass(frozen=True)
class Answer:
    status: int  # 0 when the server didn't answer.
    headers: Mapping[str, str]  # Names in small letters.
    body: bytes


Get = Callable[[str, dict[str, str]], Answer]


@dataclass(frozen=True)
class Downloaded:
    asked: int
    saved_before: int
    empty: list[str]  # Versions with no listing in any year: a name is probably wrong.
    calls_left: int | None  # None when nothing was asked.


def plan(ads: Iterable[CleanAd]) -> list[Query]:
    """What to ask so that each local car has US cars of its version, up to a year older or newer.
    The models with the most ads come first. A model with too few ads costs nothing."""
    cars = matched_cars(comparable(ads))
    per_model = Counter(car.name for _, car in cars)
    versions: dict[tuple[str, str, str, str], list[int]] = {}
    for ad, car in cars:
        if per_model[car.name] >= FEWEST_LOCAL:
            key = car.name, car.make, ",".join(car.us_models), ",".join(car.us_trims)
            versions.setdefault(key, []).append(ad.year)

    queries: list[Query] = []
    ordered = sorted(versions, key=lambda key: (-per_model[key[0]], -len(versions[key]), key))
    for key in ordered:
        name, make, model, trims = key
        small = per_model[name] < SMALL_MODEL
        years = versions[key]
        for first, last in _year_ranges(years):
            helped = sum(first - 1 <= year <= last + 1 for year in years)
            if helped < (1 if small else FEWEST_FOR_A_QUERY):
                continue
            pages = 2 if small or helped >= FEWEST_FOR_A_SECOND_PAGE else 1
            queries += [
                Query(make, model, trims, f"{first}-{last}", page) for page in range(1, pages + 1)
            ]
    return list(dict.fromkeys(queries))  # Two shown models can need the same query.


def _year_ranges(years: list[int]) -> list[tuple[int, int]]:
    needed = sorted({min(year + by, NEWEST_YEAR) for year in years for by in (-1, 0, 1)})
    ranges: list[tuple[int, int]] = []
    for year in needed:
        if ranges and year < ranges[-1][0] + YEARS_A_QUERY:
            ranges[-1] = ranges[-1][0], year
        else:
            ranges.append((year, year))
    return ranges


def download(
    queries: list[Query],
    folder: Path,
    get: Get,
    *,
    key: str,
    sleep: Callable[[float], None],
    log: Callable[[str], None],
    most_calls: int = MOST_CALLS,
) -> Downloaded:
    if not queries:
        raise UsDownloadError("nothing to ask")
    folder.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    asked = saved_before = 0
    calls_left: int | None = None
    found: dict[tuple[str, str, str], int] = {}  # Listings for each version, all years.
    totals: dict[Query, int] = {}
    for query in queries:
        first_page = Query(query.make, query.model, query.trims, query.years, 1)
        if query.page > 1 and totals.get(first_page, 0) <= PAGE_SIZE * (query.page - 1):
            continue
        file = folder / query.file_name()
        if file.exists():
            saved_before += 1
            body = file.read_bytes()
        else:
            if calls_left is not None and calls_left < CALLS_TO_KEEP:
                raise UsDownloadError(
                    f"stopped: only {calls_left} calls left this month, and {CALLS_TO_KEEP} "
                    "are kept"
                )
            if asked >= most_calls:
                raise UsDownloadError(f"stopped after {asked} calls, the most for one run")
            answer, tries = _ask(query, get, headers, sleep, most_calls - asked)
            asked += tries
            body = answer.body
            _read_answer(body, query)
            unfinished = file.with_suffix(".tmp")
            unfinished.write_bytes(body)
            unfinished.replace(file)  # A stop in the middle leaves no half answer.
            log(f"{asked:4}  {query}")
            left = answer.headers.get("x-usage-remaining", "")
            if not left.isdecimal():
                raise UsDownloadError(
                    "stopped: the answer has no x-usage-remaining, so the calls left are unknown"
                )
            calls_left = int(left)
        total, listings = _read_answer(body, query)
        totals[query] = total
        version = query.make, query.model, query.trims
        found[version] = found.get(version, 0) + len(listings)
    # A version with no car in any year is a wrong name. One with none in some years is not.
    empty = [" ".join(version) for version, listings in found.items() if not listings]
    if found and len(empty) == len(found):
        raise UsDownloadError("stopped: every answer was empty, so something is wrong")
    finished = folder / FINISHED
    # A later run can ask for a few more, and the rest are still as old as they were.
    if not finished.exists() or not finished.read_text().strip():
        oldest = min(file.stat().st_mtime for file in folder.glob("*.json"))
        finished.write_text(f"{datetime.fromtimestamp(oldest).date()}\n")
    return Downloaded(asked, saved_before, empty, calls_left)


def _ask(
    query: Query,
    get: Get,
    headers: dict[str, str],
    sleep: Callable[[float], None],
    calls_allowed: int,
) -> tuple[Answer, int]:
    """One answer, and how many requests it took."""
    tries = 0
    while True:
        answer = get(query.address(), headers)
        tries += 1
        if answer.status == 200:
            return answer, tries
        busy = answer.status in {0, 429} or answer.status >= 500
        if not busy or tries >= min(TRIES, calls_allowed):
            said = answer.status or "no answer"
            raise UsDownloadError(f"stopped at {query}: the server said {said}")
        sleep(5 * tries)


def _read_answer(body: bytes, query: Query) -> tuple[int, list[Any]]:
    try:
        answer: Any = json.loads(body)
        total, listings = answer["total"], answer["data"]
    except (ValueError, KeyError, TypeError):
        total = listings = None
    if not isinstance(total, int) or not isinstance(listings, list):
        raise UsDownloadError(f"stopped at {query}: the answer has no listings or total")
    return total, cast("list[Any]", listings)


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key to another address."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> None:
        return None


def web_get(url: str, headers: dict[str, str]) -> Answer:
    """One request, with one deadline for all of it. A socket timeout is for each read, so headers
    or a body that trickle in never reach it."""
    answers: list[Answer] = []
    thread = threading.Thread(target=lambda: answers.append(_get(url, headers)), daemon=True)
    thread.start()
    thread.join(SECONDS_FOR_AN_ANSWER)
    return answers[0] if answers else Answer(0, {}, b"")


def _get(url: str, headers: dict[str, str]) -> Answer:
    opener = urllib.request.build_opener(_NoRedirects)
    try:
        request = urllib.request.Request(url, headers=headers)
        with opener.open(request, timeout=SECONDS_FOR_AN_ANSWER) as answer:
            found = {name.lower(): value for name, value in answer.headers.items()}
            return Answer(answer.status, found, answer.read())  # Raises on half a body.
    except urllib.error.HTTPError as error:
        return Answer(error.code, {}, b"")
    except (urllib.error.URLError, HTTPException, TimeoutError, ConnectionError):
        return Answer(0, {}, b"")


def read_key(file: Path = KEY_FILE) -> str:
    try:
        key = file.read_text().strip()
    except OSError as error:
        raise UsDownloadError(f"no Auto.dev key: can't read {file}") from error
    if not key or not key.isprintable() or " " in key:
        raise UsDownloadError(f"{file} has no key in it")
    return key
