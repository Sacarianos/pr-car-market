"""Counts and asking prices from the ads that count. Nobody sees what a car sold for."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from statistics import median, quantiles

from car_market.clean import CleanAd
from car_market.store import read_only
from car_market.trims import MODELS

FEWEST_PRICES = 5  # With fewer, one odd car moves the middle price too much.

# Fields an ad can leave blank. `price_note` isn't here, because most ads don't have one.
CAN_BE_BLANK = (
    "price",
    "mileage",
    "condition",
    "transmission",
    "fuel",
    "town",
    "vehicle_type_id",
    "seller_name",
    "inbox_id",
    "description",
    "photo_date",
)


@dataclass(frozen=True)
class ModelCount:
    make: str
    model: str
    ads: int
    used: int
    new: int
    condition_unknown: int
    dealer: int
    private: int


@dataclass(frozen=True)
class PriceRange:
    """The middle price, and the range that holds the middle half of the ads."""

    ads: int
    low: int | None
    middle: int | None
    high: int | None


@dataclass(frozen=True)
class SellerPrices:
    """Used cars only. The middle years show when one side sells newer cars."""

    make: str
    model: str
    year: int | None  # None when all years are together.
    dealer: PriceRange
    private: PriceRange
    dealer_year: float | None
    private_year: float | None


@dataclass(frozen=True)
class TrimCount:
    make: str
    model: str
    ads: int
    known: int
    unknown: int


@dataclass(frozen=True)
class TrimPrices:
    trim: str | None  # None for the ads that don't say, or name more than one.
    prices: PriceRange
    middle_year: float | None


def count_models(ads: Iterable[CleanAd]) -> list[ModelCount]:
    """The ads that count, per model, most first."""
    models: defaultdict[tuple[int, int], list[CleanAd]] = defaultdict(list)
    for ad in ads:
        if ad.counts:
            models[ad.make_id, ad.model_id].append(ad)
    counts: list[ModelCount] = []
    for group in models.values():
        conditions = Counter(ad.condition for ad in group)
        dealer = sum(is_dealer(ad) for ad in group)
        counts.append(
            ModelCount(
                make=group[0].make,
                model=group[0].model,
                ads=len(group),
                used=conditions["Usado"],
                new=conditions["Nuevo"],
                condition_unknown=len(group) - conditions["Usado"] - conditions["Nuevo"],
                dealer=dealer,
                private=len(group) - dealer,
            )
        )
    return sorted(counts, key=lambda count: (-count.ads, count.make, count.model))


def seller_prices(ads: Iterable[CleanAd], by_year: bool = False) -> list[SellerPrices]:
    """Dealer and private asking prices for used cars, per model or per model and year."""
    groups: defaultdict[tuple[int, int, int | None], list[CleanAd]] = defaultdict(list)
    for ad in used_with_price(ads):
        groups[ad.make_id, ad.model_id, ad.year if by_year else None].append(ad)
    rows: list[SellerPrices] = []
    for (_, _, year), group in groups.items():
        dealer = [ad for ad in group if is_dealer(ad)]
        private = [ad for ad in group if not is_dealer(ad)]
        rows.append(
            SellerPrices(
                make=group[0].make,
                model=group[0].model,
                year=year,
                dealer=price_range(_prices(dealer)),
                private=price_range(_prices(private)),
                dealer_year=_middle_year(dealer),
                private_year=_middle_year(private),
            )
        )
    return sorted(
        rows,
        key=lambda row: (-row.dealer.ads - row.private.ads, row.make, row.model, row.year or 0),
    )


def count_trims(ads: Iterable[CleanAd]) -> list[TrimCount]:
    """How many ads name their trim, for the models that have a list of trims."""
    groups: defaultdict[tuple[int, int], list[CleanAd]] = defaultdict(list)
    for ad in ads:
        if ad.counts and (ad.make_id, ad.model_id) in MODELS:
            groups[ad.make_id, ad.model_id].append(ad)
    rows: list[TrimCount] = []
    for group in groups.values():
        known = sum(ad.trim is not None for ad in group)
        rows.append(TrimCount(group[0].make, group[0].model, len(group), known, len(group) - known))
    return sorted(rows, key=lambda row: (-row.ads, row.make, row.model))


def trim_prices(ads: Iterable[CleanAd]) -> list[TrimPrices]:
    """Asking prices per trim, for the used cars of one model. Ads of unknown trim come last."""
    groups: defaultdict[str | None, list[CleanAd]] = defaultdict(list)
    for ad in used_with_price(ads):
        groups[ad.trim].append(ad)
    rows = [
        TrimPrices(trim, price_range(_prices(group)), _middle_year(group))
        for trim, group in groups.items()
    ]
    return sorted(rows, key=lambda row: (row.trim is None, -row.prices.ads, row.trim or ""))


def used_with_price(ads: Iterable[CleanAd]) -> list[CleanAd]:
    return [ad for ad in ads if ad.price_counts and ad.condition == "Usado"]


def is_dealer(ad: CleanAd) -> bool:
    return ad.dealer_id != 0


def price_range(prices: list[int], fewest: int = FEWEST_PRICES) -> PriceRange:
    if len(prices) < fewest:
        return PriceRange(len(prices), None, None, None)
    low, middle, high = quantiles(prices, n=4, method="inclusive")
    return PriceRange(len(prices), round(low), round(middle), round(high))


def missing(db: Path) -> dict[str, int]:
    """How many saved ads leave each field blank, most first. Counts every ad, repeats too."""
    counts = ", ".join(f"count(*) - count({field})" for field in CAN_BE_BLANK)
    # Some ads have a phone link with no number in it.
    no_phone = "count(*) FILTER (WHERE phones IN ('[]', '[\"\"]'))"
    with read_only(db) as connection:
        row = connection.execute(f"SELECT {counts}, {no_phone} FROM ads").fetchone()
    blank = dict(zip([*CAN_BE_BLANK, "phones"], row, strict=True))
    return dict(sorted(blank.items(), key=lambda item: -item[1]))


def _prices(ads: list[CleanAd]) -> list[int]:
    return [ad.price for ad in ads if ad.price is not None]


def _middle_year(ads: list[CleanAd]) -> float | None:
    return median(ad.year for ad in ads) if ads else None
