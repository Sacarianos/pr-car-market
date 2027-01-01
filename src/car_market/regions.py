"""If the same car asks more in one region than on the whole island. The method, its limits, and the
rule for "more" and "less" are in `docs/regions.md`."""

import json
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import exp, log, sqrt
from random import Random
from statistics import mean, median

from car_market.clean import CleanAd
from car_market.fair import FEWEST_SIMILAR_ADS, SIMILAR_YEARS, effects, why_not
from car_market.market import is_dealer, used_with_price
from car_market.towns import REGION_OF, REGIONS, town_of

# Chosen before seeing any result. Change them only with a reason that isn't the result.
LEAST_DIFFERENCE = 2.0  # In percent.
FEWEST_SELLERS = 30
# The margin was always a 99% one, high because 6 regions are looked at each time. How it is worked
# out came after the first result: a review found that margin too narrow, because it took the prices
# of the similar ads as exact.
SURE = 2.756  # For 99% with 30 sellers.
PARTS = 10
SPLITS = 10

COUNTS_AS = {"more", "less", "same"}

Seller = tuple[str, int | str]
Cars = list[tuple[CleanAd, Seller]]
Logs = tuple[int, int, float]  # Year, miles, and the logarithm of the price.
Found = tuple[float, Seller]  # How far an ad is from similar ones, and who sells it.


@dataclass(frozen=True)
class Region:
    """The differences are in percent, and for the same car. Without enough sellers, only the number
    of ads that could be compared."""

    region: str
    ads: int
    middle: int | None  # Of every used ad of the region, so of different cars.
    difference: float | None
    margin_low: float | None
    margin_high: float | None
    counts_as: str | None


def compare_regions(models: Iterable[Sequence[CleanAd]], saved: Sequence[CleanAd]) -> list[Region]:
    """The used ads of each model, and every saved ad: for the plain middle prices, and because even
    an ad left out can show that two phones have one owner."""
    owners = _owners(saved)
    cars = [[(ad, _seller(ad, owners)) for ad in ads if why_not(ad) is None] for ads in models]
    found = _by_region(cars)
    without = [_by_region(cars, left_out) for left_out in _parts(cars)]
    prices: defaultdict[str, list[int]] = defaultdict(list)
    for ad in used_with_price(saved):
        if (region := _region(ad)) and ad.price is not None:
            prices[region].append(ad.price)
    return [
        _result(region, found[region], [part[region] for part in without], prices[region])
        for region in REGIONS
    ]


def _parts(cars: list[Cars]) -> Iterable[set[Seller]]:
    """All of the sellers in 10 parts, 10 times over. Always the same ones, so the same ads give the
    same margin."""
    sellers = sorted({seller for ads in cars for _, seller in ads})
    random = Random(0)
    for _ in range(SPLITS):
        random.shuffle(sellers)
        for part in range(PARTS):
            yield set(sellers[part::PARTS])


def _by_region(cars: list[Cars], left_out: Container[Seller] = ()) -> defaultdict[str, list[Found]]:
    found: defaultdict[str, list[Found]] = defaultdict(list)
    for ads in cars:
        for ad, seller, difference in _differences([car for car in ads if car[1] not in left_out]):
            if region := _region(ad):
                found[region].append((difference, seller))
    return found


def _differences(ads: Cars) -> Iterable[tuple[CleanAd, Seller, float]]:
    """How far each ad is from similar ones, as the logarithm of its price over theirs."""
    groups: defaultdict[tuple[bool, int], list[tuple[CleanAd, Seller, Logs]]] = defaultdict(list)
    for ad, seller in ads:
        assert ad.price is not None and ad.mileage is not None  # `why_not` asks for both.
        logs = ad.year, ad.mileage, log(ad.price)
        for year in range(ad.year - SIMILAR_YEARS, ad.year + SIMILAR_YEARS + 1):
            groups[is_dealer(ad), year].append((ad, seller, logs))
    for (_, year), group in groups.items():
        if len(group) <= FEWEST_SIMILAR_ADS:  # The ad itself is in there too.
            continue
        a_year, a_mile = effects([logs for _, _, logs in group])
        # What each one asks at the same year and miles.
        alike = [
            price - a_year * its_year - a_mile * miles for _, _, (its_year, miles, price) in group
        ]
        ordered = sorted(alike)
        years = sorted(ad.year for ad, _, _ in group)
        every_mile = sorted(miles for _, _, (_, miles, _) in group)
        for (ad, seller, (its_year, miles, _)), price in zip(group, alike, strict=True):
            if its_year == year and _reached(years, year) and _reached(every_mile, miles):
                yield ad, seller, price - _middle_without(ordered, price)


def _reached(ordered: list[int], value: int) -> bool:
    """If the others go at least as low and as high as this one of them."""
    return ordered[1] <= value <= ordered[-2]


def _middle_without(ordered: list[float], value: float) -> float:
    """The median of the others, without this one of them."""
    place, others = bisect_left(ordered, value), len(ordered) - 1
    low, high = (others - 1) // 2, others // 2
    return (ordered[low + (low >= place)] + ordered[high + (high >= place)]) / 2


def _result(
    region: str, found: list[Found], without: list[list[Found]], prices: list[int]
) -> Region:
    if len({seller for _, seller in found}) < FEWEST_SELLERS or not all(without):
        return Region(region, len(found), None, None, None, None, None)
    middle = _middle(found)
    # Without a tenth of the sellers, the middle moves about a third as much as with new sellers.
    moved = mean((_middle(part) - middle) ** 2 for part in without)
    margin = SURE * sqrt((PARTS - 1) * moved)
    difference, low, high = (
        round(100 * (exp(value) - 1), 1) for value in (middle, middle - margin, middle + margin)
    )
    counts_as = "same"
    if difference >= LEAST_DIFFERENCE and low > 0:
        counts_as = "more"
    if difference <= -LEAST_DIFFERENCE and high < 0:
        counts_as = "less"
    middle_price = 100 * round(median(prices) / 100)
    return Region(region, len(found), middle_price, difference, low, high, counts_as)


def _middle(found: list[Found]) -> float:
    return median(difference for difference, _ in found)


def _region(ad: CleanAd) -> str | None:
    town = town_of(ad.town)
    return REGION_OF[town] if town else None


def _seller(ad: CleanAd, owners: Mapping[str, str]) -> Seller:
    """A dealer, one phone for all the ads of an owner, or the ad alone. It stays in memory."""
    if is_dealer(ad):
        return "dealer", ad.dealer_id
    if phones := _phones(ad):
        return "phone", owners[phones[0]]
    return "ad", ad.ad_id


def _owners(ads: Iterable[CleanAd]) -> dict[str, str]:
    """The lowest phone of the owner of each phone. Phones in the same ad have the same owner."""
    lower: dict[str, str] = {}

    def lowest(phone: str) -> str:
        while lower.setdefault(phone, phone) != phone:
            lower[phone] = lower[lower[phone]]
            phone = lower[phone]
        return phone

    for ad in ads:
        if not is_dealer(ad) and (phones := _phones(ad)):
            together = {lowest(phone) for phone in phones}
            lower.update(dict.fromkeys(together, min(together)))
    return {phone: lowest(phone) for phone in [*lower]}


def _phones(ad: CleanAd) -> list[str]:
    return [phone for phone in json.loads(ad.phones) if any(map(str.isdigit, phone))]
