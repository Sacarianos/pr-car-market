"""If the same car asks more in one region than on the whole island. The method, its limits, and the
rule for "more" and "less" are in `docs/regions.md`."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import exp, log
from random import Random
from statistics import median

from car_market.clean import CleanAd
from car_market.fair import FEWEST_SIMILAR_ADS, SIMILAR_YEARS, adjusted, too_little, why_not
from car_market.market import is_dealer, used_with_price
from car_market.towns import REGION_OF, REGIONS, town_of

# Chosen before seeing any result. Change them only with a reason that isn't the result.
LEAST_DIFFERENCE = 2.0  # In percent.
FEWEST_SELLERS = 30
SURE = 0.99  # Of the margin. High, because 6 regions are looked at each time.
PICKS = 20_000  # With 2,000, a region at the edge of the rule changed sides by luck.

COUNTS_AS = {"more", "less", "same"}

Seller = tuple[str, int | str]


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


def compare_regions(models: Iterable[Sequence[CleanAd]], used: Sequence[CleanAd]) -> list[Region]:
    """The ads of each model, and every used ad for the plain middle prices."""
    found: defaultdict[str, list[tuple[float, Seller]]] = defaultdict(list)
    for ads in models:
        for ad, difference in _differences([ad for ad in ads if why_not(ad) is None]):
            if region := _region(ad):
                found[region].append((difference, _seller(ad)))
    prices: defaultdict[str, list[int]] = defaultdict(list)
    for ad in used_with_price(used):
        if (region := _region(ad)) and ad.price is not None:
            prices[region].append(ad.price)
    return [_result(region, found[region], prices[region]) for region in REGIONS]


def _differences(ads: list[CleanAd]) -> Iterable[tuple[CleanAd, float]]:
    """How far each ad is from similar ones, as the logarithm of its price over theirs."""
    for ad in ads:
        similar = [
            other
            for other in ads
            if other.ad_id != ad.ad_id
            and abs(other.year - ad.year) <= SIMILAR_YEARS
            and is_dealer(other) == is_dealer(ad)
        ]
        if len(similar) < FEWEST_SIMILAR_ADS or ad.price is None or ad.mileage is None:
            continue
        if too_little(similar, ad.year, ad.mileage, "similar"):
            continue
        prices, _ = adjusted(similar, ad.year, ad.mileage)
        yield ad, log(ad.price / median(prices.values()))


def _result(region: str, differences: list[tuple[float, Seller]], prices: list[int]) -> Region:
    sellers: defaultdict[Seller, list[float]] = defaultdict(list)
    for difference, seller in differences:
        sellers[seller].append(difference)
    if len(sellers) < FEWEST_SELLERS:
        return Region(region, len(differences), None, None, None, None, None)
    difference, low, high = (
        round(100 * (exp(value) - 1), 1)
        for value in (median(value for value, _ in differences), *_margin(sellers))
    )
    # One seller's ads can pull the middle to where no other choice of sellers does.
    low, high = min(low, difference), max(high, difference)
    counts_as = "same"
    if difference >= LEAST_DIFFERENCE and low > 0:
        counts_as = "more"
    if difference <= -LEAST_DIFFERENCE and high < 0:
        counts_as = "less"
    middle_price = 100 * round(median(prices) / 100)
    return Region(region, len(differences), middle_price, difference, low, high, counts_as)


def _margin(sellers: dict[Seller, list[float]]) -> tuple[float, float]:
    """Where the middle difference lands with other sellers: pick as many, at random and with
    repeats, many times over. Each comes with all of its ads, so it counts once. The picks are the
    same each time, so the same ads give the same margin."""
    order = sorted(sellers)
    ads = sorted(
        (difference, place) for place, seller in enumerate(order) for difference in sellers[seller]
    )
    random = Random(0)
    middles: list[float] = []
    for _ in range(PICKS):
        times = [0] * len(order)
        for place in random.choices(range(len(order)), k=len(order)):
            times[place] += 1
        half = sum(times[place] * len(sellers[seller]) for place, seller in enumerate(order)) / 2
        for difference, place in ads:
            half -= times[place]
            if half <= 0:
                middles.append(difference)
                break
    middles.sort()
    outside = round(PICKS * (1 - SURE) / 2)
    return middles[outside], middles[-1 - outside]


def _region(ad: CleanAd) -> str | None:
    town = town_of(ad.town)
    return REGION_OF[town] if town else None


def _seller(ad: CleanAd) -> Seller:
    """A dealer, the phones of an owner, or the ad alone. It stays in memory."""
    if is_dealer(ad):
        return "dealer", ad.dealer_id
    if any(character.isdigit() for character in ad.phones):
        return "phones", ad.phones
    return "ad", ad.ad_id
