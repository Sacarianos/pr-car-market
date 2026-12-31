"""What similar cars ask for: a typical price and a range for one car. Nobody sees what a car sold
for, so this is never what it is worth."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import exp, log
from typing import Protocol

from car_market.clean import HIGHEST_MILEAGE, CleanAd
from car_market.market import PriceRange, is_dealer, price_range
from car_market.trims import MODELS, WITH_ANOTHER_SPORT, is_sport

# Chosen by hiding 5,000 saved ads one at a time and guessing each from the rest, December 29, 2026.
# The range should hold about half of the hidden prices. It held 26% with 3 or 4 similar ads, 39%
# with 5 to 7, 42% with 8 to 11, and 48% with 50 or more. The worst misses shrank too: 466%, 345%,
# 195%, 179%. The middle price missed by 8 to 10% in all of them.
FEWEST_SIMILAR_ADS = 8
SIMILAR_YEARS = 1  # Two or three years covered more cars, and missed by more.

NOT_USED = "not marked used"
FLAT_YEAR = "Newer cars don't ask for more in these ads, so the year changed nothing."
FLAT_MILES = "More miles don't ask for less in these ads, so miles changed nothing."


class Priced(Protocol):
    """A used car with an asking price."""

    @property
    def ad_id(self) -> int: ...
    @property
    def year(self) -> int: ...
    @property
    def price(self) -> int | None: ...
    @property
    def mileage(self) -> int | None: ...


class UnknownModelError(ValueError):
    """No saved ad has that make and model, or the model has no such trim."""


@dataclass(frozen=True)
class FairPrice:
    make: str
    model: str
    year: int
    mileage: int
    trim: str | None  # None when the prices are for every trim together.
    together: PriceRange
    dealer: PriceRange
    private: PriceRange
    remarks: tuple[str, ...]  # What is special about these prices, or why there are none.
    left_out: dict[str, int]  # Ads of the same model and years, by the first reason.

    def notes(self) -> str:
        """What to know before trusting the prices, one thing per line."""
        return "\n".join(
            [
                f"{self.year} {self.make} {self.model}, {self.mileage:,} miles. These are asking "
                "prices. Nobody sees what a car sold for.",
                f"From {self.together.ads} used ads up to {SIMILAR_YEARS} year older or newer, "
                "adjusted to this year and mileage.",
                *self.remarks,
                f"{sum(self.left_out.values())} ads left out of the same model and years.",
                *(f"{count:7}  {reason}" for reason, count in self.left_out.items()),
            ]
        )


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
    reasons = {ad.ad_id: why_not(ad) or _other_car(ad, asked_trim) for ad in same_years}
    similar = [ad for ad in same_years if reasons[ad.ad_id] is None]
    remarks: list[str] = []
    by_trim = False
    if asked_trim == "SPORT" and _sport_is_another_car(same_model[0]):
        remarks.append(f"Only {same_model[0].model} Sport ads, every trim together.")
    elif plain_name_is_unclear(same_model[0]):
        remarks.append(
            f"Only ads that name an engine or trim the {same_model[0].model} Sport doesn't have. "
            "Those are often the pricier ones, so this may lean high."
        )
    elif asked_trim:
        of_trim = [ad for ad in similar if ad.trim == asked_trim]
        gap = too_little(of_trim, year, mileage, asked_trim)
        by_trim = gap is None
        if by_trim:
            similar = of_trim
            remarks.append(f"Only {asked_trim} ads.")
        else:
            remarks.append(f"{gap} So this is every trim together.")

    prices: dict[int, int] = {}
    if gap := too_little(similar, year, mileage, "similar"):
        remarks.append(f"No price. {gap}")
    else:
        prices, unchanged = adjusted(similar, year, mileage)
        remarks += unchanged

    def side(among: list[CleanAd]) -> PriceRange:
        if not prices:
            return PriceRange(len(among), None, None, None)
        return price_range([prices[ad.ad_id] for ad in among], fewest=FEWEST_SIMILAR_ADS)

    return FairPrice(
        make=same_model[0].make,
        model=same_model[0].model,
        year=year,
        mileage=mileage,
        trim=asked_trim if by_trim else None,
        together=side(similar),
        dealer=side([ad for ad in similar if is_dealer(ad)]),
        private=side([ad for ad in similar if not is_dealer(ad)]),
        remarks=tuple(remarks),
        left_out=dict(Counter(reason for reason in reasons.values() if reason).most_common()),
    )


def too_little(ads: Sequence[Priced], year: int, mileage: int, kind: str) -> str | None:
    """Why these ads can't price this car, or None. Past their years or miles the adjustment is a
    guess: it once put a Corvette at $42."""
    if len(ads) < FEWEST_SIMILAR_ADS:
        return f"Only {len(ads)} {kind} ads. It takes {FEWEST_SIMILAR_ADS}."
    years = [ad.year for ad in ads]
    miles = [ad.mileage for ad in ads if ad.mileage is not None]
    if year > max(years):
        return f"No {kind} ad is from {year} or newer."
    if year < min(years):
        return f"No {kind} ad is from {year} or older."
    if mileage > max(miles):
        return f"No {kind} ad has so many miles. The most is {max(miles):,}."
    if mileage < min(miles):
        return f"No {kind} ad has so few miles. The fewest is {min(miles):,}."
    return None


def _plain(name: str) -> str:
    return " ".join(name.split()).casefold()


def _known_trim(ad: CleanAd, trim: str | None) -> str | None:
    if trim is None or not trim.strip():
        return None
    wanted = " ".join(trim.split()).upper()
    ids = ad.make_id, ad.model_id
    model = MODELS.get(ids)
    if model is None and ids in WITH_ANOTHER_SPORT and wanted == "SPORT":
        return wanted
    if model is None:
        raise UnknownModelError(f"{ad.make} {ad.model} has no list of trims. Leave the trim out")
    known = [*model.trims]
    if model.sport_is_another_car:
        known += ["SPORT", *(f"SPORT {name}" for name in model.trims)]
    if wanted not in known:
        raise UnknownModelError(f"{ad.make} {ad.model} has no trim {trim}. Try {', '.join(known)}")
    return wanted


def why_not(ad: CleanAd) -> str | None:
    """The first reason an ad can't be compared, or None."""
    if ad.price_counts and ad.mileage_counts and ad.condition == "Usado":
        return None
    if ad.condition != "Usado" and ad.counts:
        return NOT_USED
    return next((str(reason) for reason in ad.reasons), NOT_USED)


def _sport_is_another_car(ad: CleanAd) -> bool:
    return (ad.make_id, ad.model_id) in WITH_ANOTHER_SPORT


def plain_name_is_unclear(ad: CleanAd) -> bool:
    model = WITH_ANOTHER_SPORT.get((ad.make_id, ad.model_id))
    return model is not None and bool(model.sport_engines)


def _other_car(ad: CleanAd, asked_trim: str | None) -> str | None:
    """The site files the Outlander Sport, a smaller car, under Outlander, and the Bronco Sport
    under Bronco."""
    if not _sport_is_another_car(ad):
        return None
    sport = is_sport(WITH_ANOTHER_SPORT[ad.make_id, ad.model_id], ad.title, ad.description)
    if sport is None:
        return f"{ad.model} or {ad.model} Sport, not clear"
    if sport == (asked_trim or "").startswith("SPORT"):
        return None
    return f"another car, the {ad.model} Sport" if sport else f"another car, the bigger {ad.model}"


def adjusted(ads: Sequence[Priced], year: int, mileage: int) -> tuple[dict[int, int], list[str]]:
    """What each ad would ask with this year and mileage, and a remark for each of the two that
    changed nothing. Their effect comes from the same ads, as a share of the price: a line through
    the logarithm of the prices."""
    cars = [
        (ad.ad_id, ad.year, ad.mileage, log(ad.price))
        for ad in ads
        if ad.price is not None and ad.mileage is not None
    ]
    a_year, a_mile = _effects([(car[1], car[2], car[3]) for car in cars])
    remarks: list[str] = []
    if not a_year and len({car[1] for car in cars}) > 1:
        remarks.append(FLAT_YEAR)
    if not a_mile:
        remarks.append(FLAT_MILES)
    prices = {
        ad_id: round(exp(price + a_year * (year - its_year) + a_mile * (mileage - its_miles)))
        for ad_id, its_year, its_miles, price in cars
    }
    return prices, remarks


def _effects(cars: list[tuple[int, int, float]]) -> tuple[float, float]:
    """What one more year and one more mile add to the logarithm of the price, by least squares.
    Newer never costs less and more miles never cost more: when a few ads say so, it is chance."""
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
    # Each alone, when the other can't be told apart or has the wrong sign.
    alone = (only_year, 0) if only_year else (0, only_mile)
    both = year_year * mile_mile - year_mile**2
    if both <= 1e-6 * year_year * mile_mile:  # All one year, or the miles just follow the year.
        return alone
    a_year = (year_price * mile_mile - mile_price * year_mile) / both
    a_mile = (mile_price * year_year - year_price * year_mile) / both
    if a_year < 0 and a_mile > 0:
        return alone
    if a_mile > 0:
        return only_year, 0
    if a_year < 0:
        return 0, only_mile
    return a_year, a_mile


def _dot(one: list[float], other: list[float]) -> float:
    return sum(a * b for a, b in zip(one, other, strict=True))
