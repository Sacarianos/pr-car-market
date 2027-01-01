"""The finished numbers that go public, from the ads and the US comparison. Only the fields of
`docs/public-data.md`, and never a text that a seller wrote."""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from itertools import pairwise
from statistics import median
from typing import Any, cast
from zoneinfo import ZoneInfo

from car_market.clean import CleanAd
from car_market.fair import (
    FEWEST_SIMILAR_ADS,
    FLAT_MILES,
    FLAT_YEAR,
    SIMILAR_YEARS,
    adjusted,
    plain_name_is_unclear,
    too_little,
    why_not,
)
from car_market.market import PriceRange, is_dealer, price_range, used_with_price
from car_market.regions import COUNTS_AS, compare_regions
from car_market.towns import REGION_OF, REGIONS, town_of
from car_market.trims import WITH_ANOTHER_SPORT, is_sport
from car_market.us_gap import Gap, Pair, UsAd, compare, local_name, pairs
from car_market.us_versions import NO_LIST, RAPTOR, US, us_name

# Every table and column that may be uploaded, with its lines in `docs/public-data.md`.
COLUMNS: dict[str, tuple[str, ...]] = {
    "market": ("ads", "ads_on", "us_on"),  # 1, 2, 21
    "regions": ("region",),  # 3
    "towns": ("town", "region", "ads"),  # 3
    "models": ("slug", "make", "model", "body", "ads"),  # 4, 5
    "model_years": (
        *("slug", "year", "ads", "low", "high", "lot_under", "lot_over", "lot"),  # 6 to 8
        *("dealer_ads", "dealer_price", "owner_ads", "owner_price"),  # 9, 10
        *(
            "similar_ads",
            "fewest_miles",
            "most_miles",
            "usual_miles",
            "miles_drop",
            "year_drop",
        ),  # 12 to 14
    ),
    "model_prices": ("slug", "year", "miles", "low", "middle", "high", "similar_ads"),  # 11
    "versus_us": (
        *("slug", "gap", "here_ads", "us_ads", "versions", "no_gap_reason"),  # 15, 18 to 20
        "no_drive_ads",  # 20
        *("example_year", "example_version", "example_miles"),  # 16
        *("example_here", "example_us", "example_here_ads", "example_us_ads"),  # 17, 18
    ),
    "region_results": (
        *("region", "ads_on", "ads", "middle"),  # 22
        *("difference", "margin_low", "margin_high", "counts_as"),  # 22
    ),
}
Row = dict[str, Any]

PUERTO_RICO = ZoneInfo("America/Puerto_Rico")
YEARS = range(1900, 2101)
MILES = range(10_000, 150_001, 10_000)
ROUND_TO = 100  # Dollars. Closer than that would look surer than it is.
LOT_STEPS = 12
EXAMPLE_MILES = 5_000  # An example has a round number of miles.
FARTHEST_EXAMPLE = 0.05  # From the gap of its model, so it never tells another story.
DRIVE_MATTERS = 5  # Points between the gap with 2WD and the one with 4WD.

NAME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9 .,&/()+'!-]{1,60}")
MOST_DIGITS = 6  # A phone has 7 or more.
WORDS = {"no_gap_reason": {"few_matches", "versions_unknown"}, "counts_as": COUNTS_AS}
PERCENTS = {"difference", "margin_low", "margin_high"}  # With a decimal.
MOST_PERCENT = 1_000  # The website has no room for more.

MAKES = {"Mercedes Benz": "Mercedes-Benz", "LandRover": "Land Rover", "RAM": "Ram"}
MODELS = {("Tesla", "Modelo Y"): "Model Y"}
OTHER = re.compile(r"Otr[oa]s?\b")  # The site's "Otro" is not one model.

BODIES = {1: "car", 5: "car", 12: "pickup", 13: "suv", 15: "van", 26: "car"}
# Where the site's type is "auto", "sport" or "electric", and the car is something else.
OTHER_BODIES = {
    "suv": "acura-adx audi-q3 audi-q4-e-tron bmw-x1 bmw-x2 daihatsu-rocky ford-mustang-mach-e "
    "maserati-grecale maserati-levante mazda-cx-3 mini-cooper-countryman mitsubishi-eclipse-cross "
    "nissan-ariya subaru-crosstrek subaru-outback suzuki-samurai tesla-model-x tesla-model-y "
    "toyota-rav4-prime",
    "pickup": "ford-maverick",
    "van": "gmc-savana",
}
BODY_OF = {slug: body for body, slugs in OTHER_BODIES.items() for slug in slugs.split()}


class PublicDataError(Exception):
    """These numbers can't go public."""


@dataclass(frozen=True)
class Numbers:
    tables: dict[str, list[Row]]
    left_out: list[str]  # What didn't go in, one line each.


@dataclass(frozen=True)
class Model:
    slug: str
    make: str
    model: str
    ads: list[CleanAd]  # Used, and each car once.


def public_numbers(ads: Sequence[CleanAd], us: list[UsAd], us_on: date) -> Numbers:
    used = [ad for ad in ads if ad.counts and ad.condition == "Usado"]
    if not used:
        raise PublicDataError("no used ads at all")
    possible = [ad for ad in used if ad.year in YEARS]
    models, left_out = _models(possible)
    if odd := len(used) - len(possible):
        left_out.append(f"{odd} ads have an impossible year")
    towns = Counter(town_of(ad.town) for ad in used)
    if nowhere := towns.pop(None, 0):
        left_out.append(f"{nowhere} ads have no town of Puerto Rico, so no town counts them")
    versus, not_shown = _versus_us(models, ads, us)
    years = [row for model in models for row in _years(model)]
    numbers = Numbers(
        {
            "market": [{"ads": len(used), "ads_on": _day(ads), "us_on": us_on.isoformat()}],
            "regions": [{"region": region} for region in REGIONS],
            "towns": [
                {"town": town, "region": region, "ads": towns[town]}
                for town, region in REGION_OF.items()
            ],
            "models": [
                {
                    "slug": model.slug,
                    "make": model.make,
                    "model": model.model,
                    "body": _body(model),
                    "ads": len(model.ads),
                }
                for model in models
            ],
            "model_years": [year for year, _ in years],
            "model_prices": [price for _, prices in years for price in prices],
            "versus_us": versus,
            "region_results": [
                {"region": region.region, "ads_on": _day(ads)} | asdict(region)
                for region in compare_regions([model.ads for model in models], ads)
            ],
        },
        left_out + not_shown,
    )
    check(numbers)
    return numbers


def slug_of(name: str) -> str:
    """The address of a name. The website's `src/lib/slug.ts` does the same."""
    plain = unicodedata.normalize("NFD", name)
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter)).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def name_of(ad: CleanAd) -> tuple[str, str] | None:
    """The make and model as people know them. None when the ad doesn't say which car it is."""
    ids = ad.make_id, ad.model_id
    if OTHER.match(ad.make) or OTHER.match(ad.model):
        return None
    sport = False
    if ids in WITH_ANOTHER_SPORT:
        sport = is_sport(WITH_ANOTHER_SPORT[ids], ad.title, ad.description)
        if sport is None:
            return None
    known = us_name(*ids)
    if known and ids != RAPTOR:  # The US files the Raptor under F-150, and it asks far more.
        make = US[ids][0]
        return make, known.removeprefix(f"{make} ") + (" Sport" if sport else "")
    model = MODELS.get((ad.make, ad.model), ad.model)
    # The site writes "BMW BMW X5".
    short = re.sub(rf"^{re.escape(ad.make)}\b[\s-]*", "", model, flags=re.IGNORECASE)
    return MAKES.get(ad.make, ad.make), short or model


def _models(used: list[CleanAd]) -> tuple[list[Model], list[str]]:
    """Each model with its own address, most ads first."""
    unclear: Counter[str] = Counter()
    found: defaultdict[str, defaultdict[tuple[int, int], list[CleanAd]]]
    found = defaultdict(lambda: defaultdict(list))
    names: dict[str, dict[tuple[int, int], tuple[str, str]]] = defaultdict(dict)
    for ad in used:
        name = name_of(ad)
        if name is None:
            unclear[local_name(ad)] += 1
            continue
        slug, ids = slug_of(" ".join(name)), (ad.make_id, ad.model_id)
        found[slug][ids].append(ad)
        names[slug][ids] = name
    left_out = [f"{ads} ads of {name} don't say which car it is" for name, ads in unclear.items()]
    models: list[Model] = []
    for slug, same in found.items():
        for ids in [ids for ids in same if not _can_be_public(slug, *names[slug][ids])]:
            make_id, model_id = ids
            left_out.append(
                f"{len(same.pop(ids))} ads of the site's model {model_id}, make {make_id}: "
                "its name can't go public"
            )
        if not same:
            continue
        # The model that the site added first keeps the address, so it never changes hands.
        first, *others = sorted(same)
        make, model = names[slug][first]
        models.append(Model(slug, make, model, same[first]))
        left_out += [
            f"{' '.join(names[slug][ids])} ({len(same[ids])} ads) has the address of {make} {model}"
            for ids in others
        ]
    return sorted(models, key=lambda model: (-len(model.ads), model.slug)), left_out


def _can_be_public(*names: str) -> bool:
    return all(
        NAME.fullmatch(name) and sum(map(str.isdigit, name)) <= MOST_DIGITS for name in names
    )


def _body(model: Model) -> str:
    if model.slug in BODY_OF:
        return BODY_OF[model.slug]
    kinds = Counter(ad.vehicle_type_id for ad in model.ads if ad.vehicle_type_id is not None)
    return BODIES[kinds.most_common(1)[0][0]]


def _years(model: Model) -> Iterable[tuple[Row, list[Row]]]:
    """Each year of a model, newest first, and its prices by miles."""
    if _leans_high(model):
        return
    by_year: defaultdict[int, list[CleanAd]] = defaultdict(list)
    for ad in used_with_price(model.ads):
        by_year[ad.year].append(ad)
    comparable = [ad for ad in model.ads if why_not(ad) is None]
    for year, group in sorted(by_year.items(), reverse=True):
        similar = [ad for ad in comparable if abs(ad.year - year) <= SIMILAR_YEARS]
        prices = _by_miles(similar, year)
        yield (
            {"slug": model.slug, "year": year, "ads": len(group)}
            | _asked(group)
            | {"similar_ads": len(similar)}
            | _drops(similar, year, prices),
            [
                {
                    "slug": model.slug,
                    "year": year,
                    "miles": miles,
                    "low": price.low,
                    "middle": price.middle,
                    "high": price.high,
                    "similar_ads": len(similar),
                }
                for miles, price in prices.items()
            ],
        )


def _leans_high(model: Model) -> bool:
    """The plain Bronco: only its pricier ads say that they aren't the Sport. A price from those
    would be too high, and the website has no place to say so."""
    return plain_name_is_unclear(model.ads[0]) and not model.model.endswith(" Sport")


def _asked(group: list[CleanAd]) -> Row:
    """What the ads of one year ask, as they are."""
    every = _range([_price(ad) for ad in group])
    dealers = _range([_price(ad) for ad in group if is_dealer(ad)])
    owners = _range([_price(ad) for ad in group if not is_dealer(ad)])
    row: Row = {
        "low": every.low,
        "high": every.high,
        "lot_under": None,
        "lot_over": None,
        "lot": None,
        "dealer_ads": dealers.ads,
        "dealer_price": dealers.middle,
        "owner_ads": owners.ads,
        "owner_price": owners.middle,
    }
    if every.low is None or every.high is None:
        return row
    low, high = every.low, every.high
    # The 4 middle steps share the middle half evenly. The others are as wide, and the first and
    # the last hold everything past them.
    wide = max((high - low) // 4, ROUND_TO // 4)
    lot = [0] * LOT_STEPS
    for ad in group:
        price = _price(ad)
        step = 4 + (price - low) // wide
        lot[min(step, 7) if low <= price <= high else min(max(step, 0), LOT_STEPS - 1)] += 1
    return row | {"lot": lot, "lot_under": low - 3 * wide, "lot_over": low + 7 * wide}


def _by_miles(similar: list[CleanAd], year: int) -> dict[int, PriceRange]:
    """The price at each 10,000 miles that the ads reach."""
    found = {
        miles: _range(list(adjusted(similar, year, miles)[0].values()))
        for miles in MILES
        if too_little(similar, year, miles, "similar") is None
    }
    # A very cheap car can round to $0 with many miles.
    return {miles: price for miles, price in found.items() if price.low}


def _drops(similar: list[CleanAd], year: int, prices: dict[int, PriceRange]) -> Row:
    """How far the ads reach, and what the price loses with miles and with a year. A drop is
    missing when the ads can't show one, and never $0 for that."""
    row: Row = dict.fromkeys(
        ("fewest_miles", "most_miles", "usual_miles", "miles_drop", "year_drop")
    )
    if not prices:
        return row
    every = [_miles(ad) for ad in similar]
    usual = round(median(every))
    _, flat = adjusted(similar, year, usual)
    of_year = [_miles(ad) for ad in similar if ad.year == year]
    typical = median(of_year if len(of_year) >= FEWEST_SIMILAR_ADS else every)
    fewest, most = min(every), max(every)
    row |= {
        "fewest_miles": fewest,
        "most_miles": most,
        "usual_miles": min(max(1_000 * round(typical / 1_000), fewest), most),
    }
    if len(prices) > 1 and FLAT_MILES not in flat:
        first, *_, last = (_middle(price) for price in prices.values())
        row["miles_drop"] = first - last or None  # Under $100 rounds to nothing.
    if min(ad.year for ad in similar) < year and FLAT_YEAR not in flat:
        now, older = (
            _middle(_range(list(adjusted(similar, its_year, usual)[0].values())))
            for its_year in (year, year - 1)
        )
        row["year_drop"] = now - older or None
    return row


def _versus_us(
    models: list[Model], ads: Sequence[CleanAd], us: list[UsAd]
) -> tuple[list[Row], list[str]]:
    slugs = {f"{model.make} {model.model}": model.slug for model in models}
    for model in models:  # A model left out keeps the site's own spelling.
        slugs.setdefault(local_name(model.ads[0]), model.slug)
    kept = {ad.ad_id for model in models for ad in model.ads}
    ads = [ad for ad in ads if ad.ad_id in kept]
    # The US has the Raptor as an F-150. Here each has its own page, and its own comparison.
    raptors = [ad for ad in ads if (ad.make_id, ad.model_id) == RAPTOR]
    others = [ad for ad in ads if (ad.make_id, ad.model_id) != RAPTOR]
    rows, left_out = _compared(others, us, slugs)
    if "Ford Raptor" in slugs:
        more, _ = _compared(raptors, us, {"Ford F-150": slugs["Ford Raptor"]})
        rows += more
    return rows, left_out


def _compared(
    ads: list[CleanAd], us: list[UsAd], slugs: dict[str, str]
) -> tuple[list[Row], list[str]]:
    """The comparison of each model that has an address in `slugs`, and the names without one."""
    report = compare(ads, us)
    matched: defaultdict[str, list[Pair]] = defaultdict(list)
    for pair in pairs(ads, us):
        matched[pair.car.name].append(pair)
    empty = dict.fromkeys(COLUMNS["versus_us"])
    rows: list[Row] = []
    left_out: list[str] = []
    for gap in report.rows:
        name = f"{gap.make} {gap.model}"
        if name not in slugs:  # The site has no such model, like the Civic Si.
            left_out.append(f"the US comparison of {name}: it isn't a model of its own here")
            continue
        rows.append(
            empty
            | {
                "slug": slugs[name],
                "gap": round(gap.gap * 100),
                "here_ads": gap.local_ads,
                "us_ads": gap.us_ads,
                "versions": list(gap.versions),
                "no_drive_ads": _no_drive(gap),
            }
            | _example(gap, matched[name])
        )
    for left in report.left_out:
        reason = "versions_unknown" if left.reason == NO_LIST else "few_matches"
        here = left.ads - sum(left.why.values())
        if left.model in slugs:
            rows.append(
                empty | {"slug": slugs[left.model], "here_ads": here, "no_gap_reason": reason}
            )
        else:
            left_out.append(f"the US comparison of {left.model}: it isn't a model of its own here")
    return rows, left_out


def _no_drive(gap: Gap) -> int | None:
    """How many ads don't say 2WD or 4WD, when they are half or more and it matters."""
    if gap.by_drive is None or 2 * gap.no_drive_ads < gap.local_ads:
        return None
    two, four = gap.by_drive
    return gap.no_drive_ads if round(100 * abs(two - four)) >= DRIVE_MATTERS else None


def _example(gap: Gap, group: list[Pair]) -> Row:
    """One year and version with enough ads on both sides, that tells the same as its model. The
    one with the most ads here."""
    best: Row = {}
    kinds = {(pair.car.version, pair.car.power, pair.ad.year) for pair in group}
    for version, power, year in sorted(kinds):
        near = [
            pair
            for pair in group
            if (pair.car.version, pair.car.power) == (version, power)
            and abs(pair.ad.year - year) <= SIMILAR_YEARS
        ]
        here = [pair.ad for pair in near]
        there = list(
            {
                other.ad_id: other
                for pair in near
                for other in pair.us_ads
                if abs(other.year - year) <= SIMILAR_YEARS
            }.values()
        )
        miles = EXAMPLE_MILES * round(median(_miles(ad) for ad in here) / EXAMPLE_MILES)
        if too_little(here, year, miles, "local") or too_little(there, year, miles, "US"):
            continue
        ours = _middle(_range(list(adjusted(here, year, miles)[0].values())))
        theirs = _middle(_range(list(adjusted(there, year, miles)[0].values())))
        if abs(ours / theirs - 1 - gap.gap) > FARTHEST_EXAMPLE:
            continue
        if len(here) > best.get("example_here_ads", 0):
            best = {
                "example_year": year,
                "example_version": version,
                "example_miles": miles,
                "example_here": ours,
                "example_us": theirs,
                "example_here_ads": len(here),
                "example_us_ads": len(there),
            }
    return best


def check(numbers: Numbers) -> None:
    """The last look before anything leaves the laptop."""
    if numbers.tables.keys() != COLUMNS.keys():
        raise PublicDataError(f"not the approved tables: {', '.join(numbers.tables)}")
    for table, rows in numbers.tables.items():
        for row in rows:
            if row.keys() != set(COLUMNS[table]):
                raise PublicDataError(f"not the approved fields of {table}: {', '.join(row)}")
            for column, value in row.items():
                parts = cast(list[object], value) if isinstance(value, list) else [value]
                for part in parts:
                    _check_value(table, column, part)
    for table in ("models", "versus_us"):
        for one, other in pairwise(sorted(row["slug"] for row in numbers.tables[table])):
            if one == other:
                raise PublicDataError(f"{table} has the address {one} twice")
    for row in numbers.tables["region_results"]:
        low, middle, high = row["margin_low"], row["difference"], row["margin_high"]
        if middle is not None and not -100 <= low <= middle <= high < MOST_PERCENT:
            raise PublicDataError(f"{row['region']} has a margin that can't be right")
    reach = {
        (row["slug"], row["year"]): (row["fewest_miles"], row["most_miles"])
        for row in numbers.tables["model_years"]
    }
    for row in numbers.tables["model_prices"]:
        fewest, most = reach[row["slug"], row["year"]]
        if fewest is None or not fewest <= row["miles"] <= most:
            raise PublicDataError(
                f"{row['slug']} {row['year']} has a price for {row['miles']:,} miles, and its ads "
                "don't reach them"
            )


def _check_value(table: str, column: str, value: object) -> None:
    if value is None or type(value) is int or (type(value) is float and column in PERCENTS):
        return
    if not isinstance(value, str):
        raise PublicDataError(f"{table}.{column} is not a number or a name")
    if column in {"ads_on", "us_on"}:
        date.fromisoformat(value)
    elif value in WORDS.get(column, ()):
        return
    elif not _can_be_public(value):
        # Without the text: it goes to a log and a popup.
        raise PublicDataError(f"{table}.{column} has a text that isn't a name")


def _range(prices: list[int]) -> PriceRange:
    found = price_range(prices, fewest=FEWEST_SIMILAR_ADS)
    if found.low is None or found.middle is None or found.high is None:
        return found
    low, middle, high = (
        ROUND_TO * round(price / ROUND_TO) for price in (found.low, found.middle, found.high)
    )
    return PriceRange(found.ads, low, middle, high)


def _middle(price: PriceRange) -> int:
    assert price.middle is not None
    return price.middle


def _price(ad: CleanAd) -> int:
    assert ad.price is not None
    return ad.price


def _miles(ad: CleanAd) -> int:
    assert ad.mileage is not None
    return ad.mileage


def _day(ads: Sequence[CleanAd]) -> str:
    """The day in Puerto Rico of the newest page we saved."""
    newest = max(ad.last_seen for ad in ads)
    return datetime.fromisoformat(newest).astimezone(PUERTO_RICO).date().isoformat()
