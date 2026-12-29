"""What similar cars ask for: a typical price and a range for one car. Nobody sees what a car sold
for, so this is never what it is worth."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from math import exp, log

from car_market.clean import HIGHEST_MILEAGE, CleanAd
from car_market.market import PriceRange, is_dealer, price_range
from car_market.trims import MODELS

# Chosen by hiding one saved ad at a time and guessing its price from the rest, December 29, 2026.
# The range should hold about half of the hidden prices. With 5 to 7 similar ads it held 28%, with 8
# to 11 it held 40%, and with 50 or more 52%. The middle price missed by 10% or so in all of them.
FEWEST_SIMILAR_ADS = 8
SIMILAR_YEARS = 1  # Two or three years covered more cars, and missed by more.

NOT_USED = "not marked used"


class UnknownModelError(ValueError):
    """No saved ad has that make and model, or the model has no such trim."""


@dataclass(frozen=True)
class FairPrice:
    make: str
    model: str
    year: int
    mileage: int
    trim: str | None  # None when the prices are for every trim together.
    asked_trim: str | None
    ads_of_trim: int
    together: PriceRange
    dealer: PriceRange
    private: PriceRange
    fewest_miles: int | None  # Among the similar ads.
    most_miles: int | None
    left_out: dict[str, int]  # Ads of the same model and years, by the first reason.

    def notes(self) -> str:
        """What to know before trusting the prices, one thing per line."""
        lines = [
            f"{self.year} {self.make} {self.model}, {self.mileage:,} miles. These are asking "
            "prices. Nobody sees what a car sold for.",
            f"From {self.together.ads} used ads up to {SIMILAR_YEARS} year older or newer, each "
            "adjusted to this year and mileage.",
        ]
        if self.trim:
            lines.append(f"Only {self.trim} ads.")
        elif self.asked_trim:
            lines.append(
                f"Only {self.ads_of_trim} ads say {self.asked_trim}, "
                "so this is every trim together."
            )
        if self.together.middle is None:
            lines.append(f"Too few ads for a price. It takes {FEWEST_SIMILAR_ADS}.")
        elif self.most_miles is not None and self.mileage > self.most_miles:
            lines.append(
                f"Careful: no similar ad has so many miles. The most is {self.most_miles:,}."
            )
        elif self.fewest_miles is not None and self.mileage < self.fewest_miles:
            lines.append(
                f"Careful: no similar ad has so few miles. The fewest is {self.fewest_miles:,}."
            )
        lines.append(f"{sum(self.left_out.values())} ads left out of the same model and years.")
        lines += [f"{count:7}  {reason}" for reason, count in self.left_out.items()]
        return "\n".join(lines)


def fair_price(
    ads: Iterable[CleanAd],
    make: str,
    model: str,
    year: int,
    mileage: int,
    trim: str | None = None,
) -> FairPrice:
    """Compare a used car with the ads for the same model, and the same trim when enough say it."""
    if not 0 <= mileage <= HIGHEST_MILEAGE:
        raise ValueError(f"mileage must be from 0 to {HIGHEST_MILEAGE:,}, not {mileage:,}")
    names = _plain(make), _plain(model)
    same_model = [ad for ad in ads if (_plain(ad.make), _plain(ad.model)) == names]
    if not same_model:
        raise UnknownModelError(f"no ads for {make} {model}. Spell it as in the tables above")
    asked_trim = _known_trim(same_model[0], trim)

    same_years = [ad for ad in same_model if abs(ad.year - year) <= SIMILAR_YEARS]
    reasons = {ad.ad_id: _why_not(ad) for ad in same_years}
    similar = [ad for ad in same_years if reasons[ad.ad_id] is None]
    of_trim = [ad for ad in similar if ad.trim == asked_trim] if asked_trim else []
    enough = len(of_trim) >= FEWEST_SIMILAR_ADS
    if enough:
        similar = of_trim

    prices = _adjusted(similar, year, mileage)
    miles = [ad.mileage for ad in similar if ad.mileage is not None]
    return FairPrice(
        make=same_model[0].make,
        model=same_model[0].model,
        year=year,
        mileage=mileage,
        trim=asked_trim if enough else None,
        asked_trim=asked_trim,
        ads_of_trim=len(of_trim),
        together=_range(list(prices.values())),
        dealer=_range([prices[ad.ad_id] for ad in similar if is_dealer(ad)]),
        private=_range([prices[ad.ad_id] for ad in similar if not is_dealer(ad)]),
        fewest_miles=min(miles, default=None),
        most_miles=max(miles, default=None),
        left_out=dict(Counter(reason for reason in reasons.values() if reason).most_common()),
    )


def _plain(name: str) -> str:
    return " ".join(name.split()).casefold()


def _known_trim(ad: CleanAd, trim: str | None) -> str | None:
    if trim is None or not trim.strip():
        return None
    wanted = " ".join(trim.split()).upper()
    model = MODELS.get((ad.make_id, ad.model_id))
    if model is None:
        raise UnknownModelError(f"{ad.make} {ad.model} has no list of trims. Leave the trim out")
    known = [*model.trims]
    if model.sport_is_another_car:
        known += ["SPORT", *(f"SPORT {name}" for name in model.trims)]
    if wanted not in known:
        raise UnknownModelError(f"{ad.make} {ad.model} has no trim {trim}. Try {', '.join(known)}")
    return wanted


def _why_not(ad: CleanAd) -> str | None:
    """The first reason an ad can't be compared, or None."""
    if ad.price_counts and ad.mileage_counts and ad.condition == "Usado":
        return None
    if ad.condition != "Usado" and ad.counts:
        return NOT_USED
    return next((str(reason) for reason in ad.reasons), NOT_USED)


def _range(prices: list[int]) -> PriceRange:
    return price_range(prices, fewest=FEWEST_SIMILAR_ADS)


def _adjusted(ads: list[CleanAd], year: int, mileage: int) -> dict[int, int]:
    """What each ad would ask with this year and mileage. The effect of both comes from the same
    ads, as a share of the price: a line through the logarithm of the prices."""
    cars = [
        (ad.ad_id, ad.year, ad.mileage, log(ad.price))
        for ad in ads
        if ad.price is not None and ad.mileage is not None
    ]
    a_year, a_mile = _effects([(car[1], car[2], car[3]) for car in cars])
    return {
        ad_id: round(exp(price + a_year * (year - its_year) + a_mile * (mileage - its_miles)))
        for ad_id, its_year, its_miles, price in cars
    }


def _effects(cars: list[tuple[int, int, float]]) -> tuple[float, float]:
    """What one more year and one more mile add to the logarithm of the price, by least squares.
    Newer never costs less and more miles never cost more: when a few ads say so, it is chance."""
    if not cars:
        return 0, 0
    middle_year, middle_miles, middle_price = (
        sum(column) / len(cars) for column in zip(*cars, strict=True)
    )
    years = [car[0] - middle_year for car in cars]
    miles = [car[1] - middle_miles for car in cars]
    prices = [car[2] - middle_price for car in cars]
    year_year, mile_mile, year_mile = _dot(years, years), _dot(miles, miles), _dot(years, miles)
    year_price, mile_price = _dot(years, prices), _dot(miles, prices)
    only_year = max(0, year_price / year_year) if year_year else 0
    only_mile = min(0, mile_price / mile_mile) if mile_mile else 0
    both = year_year * mile_mile - year_mile**2
    if both <= 1e-6 * year_year * mile_mile:  # All one year, or the miles just follow the year.
        return (only_year, 0) if year_year else (0, only_mile)
    a_year = (year_price * mile_mile - mile_price * year_mile) / both
    a_mile = (mile_price * year_year - year_price * year_mile) / both
    if a_mile > 0:
        return only_year, 0
    if a_year < 0:
        return 0, only_mile
    return a_year, a_mile


def _dot(one: list[float], other: list[float]) -> float:
    return sum(a * b for a, b in zip(one, other, strict=True))
