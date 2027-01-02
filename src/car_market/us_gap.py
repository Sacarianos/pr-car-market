"""How much more or less used cars ask in Puerto Rico than in the US. Each local dealer ad is
compared with US dealer ads of the same model and version, moved to its year and mileage. No tax,
no shipping. Private sellers ask less, and the US ads have none, so they are left out."""

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from statistics import median
from typing import Any

from car_market.clean import REAL_MILEAGE, CleanAd
from car_market.fair import FEWEST_SIMILAR_ADS, SIMILAR_YEARS, adjusted, too_little
from car_market.market import is_dealer
from car_market.us_versions import NO_LIST, LocalCar, local_car, us_name

FEWEST_LOCAL = 8  # Matched local ads for a score.
FEWEST_US = FEWEST_SIMILAR_ADS  # US ads of the version, up to a year older or newer.
OLDEST_YEAR = 2015
POPULAR = 30  # Used dealer ads. A model this popular with no list of versions is named as left out.
LOWEST_US_PRICE = 3_000  # Less is a down payment or a placeholder.

TOO_FEW_US = f"fewer than {FEWEST_US} US ads like it"
NOT_REACHED = "US ads don't reach its year or miles"


class UsDataError(Exception):
    """A saved answer can't be read."""


@dataclass(frozen=True)
class UsAd:
    ad_id: int
    make: str
    model: str
    trim: str
    year: int
    price: int
    mileage: int
    power: str
    four_wheel: bool | None
    doors: int | None


@dataclass(frozen=True)
class Saved:
    ads: list[UsAd]
    skipped: int  # Listings without a price or miles to compare.


@dataclass(frozen=True)
class Gap:
    make: str
    model: str
    versions: dict[str, int]  # Matched local ads of each.
    local_ads: int
    us_ads: int
    local_middle: int
    us_middle: int  # The middle of what the US asks for each of those cars.
    gap: float  # The middle of each car's own gap. 0.2 means 20% more here.
    no_drive_ads: int  # Matched local ads that don't say 2WD or 4WD.
    # The gap of those ads against US ads that are 2WD, then 4WD. None when fewer than 8 of them can
    # be compared with both.
    by_drive: tuple[float, float] | None


@dataclass(frozen=True)
class LeftOut:
    model: str
    ads: int
    reason: str
    why: dict[str, int]  # Ads that could not be matched, by reason.


@dataclass(frozen=True)
class Report:
    rows: list[Gap]
    left_out: list[LeftOut]


@dataclass(frozen=True)
class Pair:
    """One local ad and the US price of a car like it."""

    ad: CleanAd
    car: LocalCar
    us_price: int
    us_ads: tuple[UsAd, ...]


def comparable(ads: Iterable[CleanAd]) -> list[CleanAd]:
    return [
        ad
        for ad in ads
        if ad.price_counts and ad.mileage_counts and ad.condition == "Usado" and is_dealer(ad)
    ]


def one_of_each(ads: Iterable[CleanAd]) -> list[CleanAd]:
    """Ads of one model with the same year, miles and price are one car, posted under several
    accounts. The newest one stays."""
    cars: dict[tuple[int, ...], CleanAd] = {}
    for ad in ads:
        assert ad.price is not None and ad.mileage is not None
        same: tuple[int, ...] = (ad.make_id, ad.model_id, ad.year, ad.mileage, ad.price)
        cars[same if ad.mileage >= REAL_MILEAGE else (ad.ad_id,)] = ad
    return list(cars.values())


def matched_cars(ads: Iterable[CleanAd]) -> list[tuple[CleanAd, LocalCar]]:
    """The ads whose version is clear, and that are not too old to compare."""
    found = ((ad, local_car(ad)) for ad in ads if ad.year >= OLDEST_YEAR)
    return [(ad, car) for ad, car in found if isinstance(car, LocalCar)]


def match(ad: CleanAd, car: LocalCar, us: list[UsAd]) -> Pair | str:
    """The US price of this car, or why there is none."""
    trims = {_name(trim) for trim in car.us_trims}
    models = {_name(model) for model in car.us_models}
    same = [
        other
        for other in us
        if _name(other.make) == _name(car.make)
        and _name(other.model) in models
        and _name(other.trim) in trims
        and not (car.model in {"Wrangler", "Bronco"} and other.doors == 2)
    ]
    # A hybrid is never compared with a gas car. A version that only comes as a hybrid, like the
    # X5 45e, is often not called one.
    powered = [other for other in same if other.power == car.power]
    if powered or car.power != "gas":
        same = powered
    if car.four_wheel is not None:
        same = [other for other in same if other.four_wheel == car.four_wheel]
    similar = [other for other in same if abs(other.year - ad.year) <= SIMILAR_YEARS]
    if len(similar) < FEWEST_US:
        return TOO_FEW_US
    assert ad.mileage is not None
    if too_little(similar, ad.year, ad.mileage, "US"):
        return NOT_REACHED
    prices, _ = adjusted(similar, ad.year, ad.mileage)
    return Pair(ad, car, round(median(prices.values())), tuple(similar))


def pairs(ads: Iterable[CleanAd], us: list[UsAd]) -> list[Pair]:
    found = (match(ad, car, us) for ad, car in matched_cars(one_of_each(comparable(ads))))
    return [pair for pair in found if isinstance(pair, Pair)]


def compare(ads: Iterable[CleanAd], us: list[UsAd]) -> Report:
    matched: dict[str, list[Pair]] = {}
    why: dict[str, Counter[str]] = {}
    listed: set[str] = set()
    for ad in one_of_each(comparable(ads)):
        car: LocalCar | str
        car = "older than 2015" if ad.year < OLDEST_YEAR else local_car(ad)
        with_list = us_name(ad.make_id, ad.model_id)
        name = car.name if isinstance(car, LocalCar) else with_list or local_name(ad)
        if with_list:
            listed.add(name)
        found = match(ad, car, us) if isinstance(car, LocalCar) else car
        if isinstance(found, Pair):
            matched.setdefault(name, []).append(found)
        else:
            why.setdefault(name, Counter())[found] += 1

    rows: list[Gap] = []
    left_out: list[LeftOut] = []
    for name in sorted({*matched, *why}):
        group = matched.get(name, [])
        reasons = why.get(name, Counter[str]())
        total = len(group) + reasons.total()
        if len(group) >= FEWEST_LOCAL:
            rows.append(_row(group, us))
        elif name in listed and total >= FEWEST_LOCAL:
            reason = f"only {len(group)} ads could be matched. It takes {FEWEST_LOCAL}"
            left_out.append(LeftOut(name, total, reason, dict(reasons.most_common())))
        elif name not in listed and total >= POPULAR:
            left_out.append(LeftOut(name, total, NO_LIST, {NO_LIST: total}))
    rows.sort(key=lambda row: -row.gap)
    left_out.sort(key=lambda row: -row.ads)
    return Report(rows, left_out)


def local_name(ad: CleanAd) -> str:
    return ad.model if ad.model.startswith(ad.make) else f"{ad.make} {ad.model}"


def _gap_of(pairs_: list[Pair]) -> float:
    return median(_price(pair) / pair.us_price - 1 for pair in pairs_)


def _by_drive(silent: list[Pair], us: list[UsAd]) -> tuple[float, float] | None:
    """Only the ads that can be compared both ways, so that nothing but the drive changes."""
    kinds = [(four, [other for other in us if other.four_wheel == four]) for four in (False, True)]
    both: list[list[Pair]] = []
    for pair in silent:
        found = [match(pair.ad, replace(pair.car, four_wheel=four), ads) for four, ads in kinds]
        matched = [one for one in found if isinstance(one, Pair)]
        if len(matched) == len(kinds):
            both.append(matched)
    if len(both) < FEWEST_LOCAL:
        return None
    return _gap_of([two for two, _ in both]), _gap_of([four for _, four in both])


def _row(group: list[Pair], us: list[UsAd]) -> Gap:
    car = group[0].car
    silent = [pair for pair in group if pair.car.four_wheel is None]
    return Gap(
        make=car.make,
        model=car.name.removeprefix(f"{car.make} "),
        versions=dict(Counter(pair.car.version for pair in group).most_common()),
        local_ads=len(group),
        us_ads=len({other.ad_id for pair in group for other in pair.us_ads}),
        local_middle=round(median(_price(pair) for pair in group)),
        us_middle=round(median(pair.us_price for pair in group)),
        gap=_gap_of(group),
        no_drive_ads=len(silent),
        by_drive=_by_drive(silent, us),
    )


def _price(pair: Pair) -> int:
    assert pair.ad.price is not None
    return pair.ad.price


def table(report: Report) -> str:
    lines = [
        "Used cars at dealers: asking price in Puerto Rico against US dealer asking prices for "
        "the same version, year and miles.",
        "No tax and no shipping. Nobody sees what a car sold for. +20% means 20% more here.",
        "2WD to 4WD: the gap of the ads that don't say their drive, against US ads of each kind.",
        "",
        f"{'model':28}{'here':>5}{'US':>5}{'middle here':>12}{'middle US':>11}{'gap':>6}"
        f"{'2WD to 4WD':>15}  versions (ads here)",
    ]
    for row in report.rows:
        versions = ", ".join(f"{name} {count}" for name, count in row.versions.items())
        drive = "-"
        if row.by_drive:
            drive = " to ".join(f"{gap:+.0%}" for gap in row.by_drive)
        lines.append(
            f"{row.make + ' ' + row.model:28}{row.local_ads:5}{row.us_ads:5}"
            f"{row.local_middle:>12,}{row.us_middle:>11,}{row.gap:>+6.0%}"
            f"{drive:>15}  {versions}"
        )
    lines += ["", f"Left out ({len(report.left_out)})"]
    for left in report.left_out:
        why = ", ".join(f"{count} {reason}" for reason, count in left.why.items())
        lines.append(f"{left.model:28}{left.ads:5} ads  {left.reason}. {why}")
    return "\n".join(lines)


@cache  # The same few hundred names, millions of times.
def _name(text: str) -> str:
    return re.sub(r"[^A-Z0-9.]", "", text.upper())


def read_saved(folder: Path) -> Saved:
    """Every listing with a price and miles, from all saved answers, each car once."""
    found: dict[str, UsAd] = {}
    skipped: set[str] = set()
    for file in sorted(folder.glob("*.json")):
        try:
            listings: Any = json.loads(file.read_bytes())["data"]
            for listing in listings:
                vehicle: Any = listing["vehicle"]
                retail: Any = listing.get("retailListing") or {}
                price, miles = retail.get("price"), retail.get("miles")
                vin = str(listing["vin"])
                priced = isinstance(price, int) and price >= LOWEST_US_PRICE
                if not priced or not isinstance(miles, int) or miles <= 0:
                    skipped.add(vin)
                    continue
                series = str(vehicle.get("series") or "")
                doors = re.search(r"\b([24])dr\b", series)
                found[vin] = UsAd(
                    ad_id=found[vin].ad_id if vin in found else len(found),
                    make=str(vehicle["make"]),
                    model=str(vehicle["model"]),
                    trim=str(vehicle.get("trim") or ""),
                    year=int(vehicle["year"]),
                    price=price,
                    mileage=miles,
                    power=_power(f"{series} {vehicle.get('fuel') or ''}".lower()),
                    four_wheel=_four_wheel(str(vehicle.get("drivetrain") or "")),
                    doors=int(doors[1]) if doors else None,
                )
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise UsDataError(f"{file.name} can't be read: {error!r}") from error
    if not found:
        raise UsDataError(f"no listing in {folder} has a price and miles: did Auto.dev change?")
    return Saved(list(found.values()), len(skipped - found.keys()))


def _power(series: str) -> str:
    if "diesel" in series:
        return "diesel"
    electric = "plug-in" in series or ("hybrid" in series and "mild hybrid" not in series)
    return "hybrid" if electric else "gas"


def _four_wheel(drivetrain: str) -> bool | None:
    if drivetrain.upper() in {"4WD", "AWD"}:
        return True
    return False if drivetrain.upper() in {"FWD", "RWD"} else None
