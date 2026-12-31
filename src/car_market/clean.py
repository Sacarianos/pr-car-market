"""Decide which saved ads the analysis counts. Reads the database and never changes it."""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from statistics import median

from car_market.store import read_only
from car_market.trims import find_trim

# The site's ids. It has one for hybrids too, but no saved ad shows which.
CAR_TYPES = {1, 5, 12, 13, 15, 26}  # Cars, sport, pickups, SUVs, vans, electric.
OTHER_TYPES = {2, 6, 16, 17, 19, 22}  # Big trucks, machinery, RVs, golf carts, trailers.

LOWEST_PRICE, HIGHEST_PRICE = 500, 1_000_000
SIMILAR_YEARS = 2
FEWEST_SIMILAR = 5
LOWEST_SHARE, HIGHEST_SHARE = 1 / 3, 4  # Of the middle price of similar cars.

# Sellers type 78 for 78,000, and dealers put the same 5 or 10 on many new cars.
REAL_MILEAGE = 1_000
HIGHEST_MILEAGE = 500_000
HIGHEST_MILEAGE_A_YEAR = 40_000

STOCK_NUMBER = (
    r"(?<!\bin\s)(?<!\ben\s)\bstock"
    r"(?:(?:\s*(?:[#:]|(?:number|no)\b\.?))+\s*|\s+(?=[a-z][\w-]*\d{5}))"  # Marked, or like T12345.
    r"(?!(?:19|20)\d\d(?!-?\w))"  # A year.
    r"(?!(?:1[-.\s]?)?\d{3}[-.\s]?\d{3}[-.\s]?\d{4}(?!-?\w))"  # A phone.
    r"(?=[\w-]*\d)(\w+(?:-\w+)*)(?!-?\w|[.,]\d)"
)


class Reason(StrEnum):
    NOT_A_CAR = "not a car"
    UNKNOWN_TYPE = "vehicle type not known"
    REPEAT = "repeat of another ad"
    NO_PRICE = "no price"
    PRICE = "price looks wrong"
    NO_MILEAGE = "no mileage, and not marked new"
    LOW_MILEAGE = "mileage too low for its age"
    HIGH_MILEAGE = "mileage too high for its age"


NOT_COUNTED = (Reason.NOT_A_CAR, Reason.UNKNOWN_TYPE, Reason.REPEAT)
NO_PRICE_MATH = (Reason.NO_PRICE, Reason.PRICE)
NO_MILEAGE_MATH = (Reason.NO_MILEAGE, Reason.LOW_MILEAGE, Reason.HIGH_MILEAGE)


@dataclass(frozen=True)
class SavedAd:
    """The parts of an ad the analysis needs, as the ad wrote them."""

    ad_id: int
    title: str
    make_id: int
    make: str
    model_id: int
    model: str
    year: int
    price: int | None
    mileage: int | None
    condition: str | None
    vehicle_type_id: int | None
    town: str | None
    dealer_id: int
    phones: str
    description: str | None
    last_seen: str


@dataclass(frozen=True)
class CleanAd(SavedAd):
    reasons: tuple[Reason, ...]
    trim: str | None  # None when it isn't known, or the model has no list.

    @property
    def counts(self) -> bool:
        return not set(self.reasons) & set(NOT_COUNTED)

    @property
    def price_counts(self) -> bool:
        return self.counts and not set(self.reasons) & set(NO_PRICE_MATH)

    @property
    def mileage_counts(self) -> bool:
        flagged = set(self.reasons) & set(NO_MILEAGE_MATH)
        return self.counts and self.mileage is not None and not flagged


def clean_ads(db: Path) -> list[CleanAd]:
    """Every saved ad, oldest id first, with the reasons to leave it out."""
    columns = ", ".join(SavedAd.__dataclass_fields__)
    with read_only(db) as connection:
        rows = connection.execute(f"SELECT {columns} FROM ads ORDER BY ad_id").fetchall()
    ads = [SavedAd(*row) for row in rows]

    reasons: dict[int, list[Reason]] = {ad.ad_id: _own_reasons(ad) for ad in ads}
    cars = [ad for ad in ads if ad.vehicle_type_id in CAR_TYPES]
    repeats = _repeats(cars)
    for ad_id in repeats:
        reasons[ad_id].append(Reason.REPEAT)
    for ad_id in _far_from_similar([ad for ad in cars if ad.ad_id not in repeats]):
        reasons[ad_id].append(Reason.PRICE)
    return [
        CleanAd(
            **vars(ad),
            reasons=tuple(reasons[ad.ad_id]),
            trim=find_trim(ad.make_id, ad.model_id, ad.title, ad.description),
        )
        for ad in ads
    ]


def _own_reasons(ad: SavedAd) -> list[Reason]:
    """What the ad shows without looking at any other ad."""
    found: list[Reason] = []
    if ad.vehicle_type_id not in CAR_TYPES:
        known = ad.vehicle_type_id in OTHER_TYPES
        found.append(Reason.NOT_A_CAR if known else Reason.UNKNOWN_TYPE)
    if ad.price is None:
        found.append(Reason.NO_PRICE)
    elif not _possible(ad.price):
        found.append(Reason.PRICE)

    seen_year = int(ad.last_seen[:4])
    years = max(1, seen_year - ad.year + 1)  # A 2027 model is already for sale in 2026.
    if not ad.mileage:
        if ad.condition != "Nuevo":
            found.append(Reason.NO_MILEAGE)
    elif ad.mileage > min(HIGHEST_MILEAGE, years * HIGHEST_MILEAGE_A_YEAR):
        found.append(Reason.HIGH_MILEAGE)
    elif ad.mileage < REAL_MILEAGE and ad.condition != "Nuevo" and seen_year - ad.year >= 2:
        found.append(Reason.LOW_MILEAGE)
    return found


def _possible(price: int) -> bool:
    return LOWEST_PRICE <= price <= HIGHEST_PRICE


def _far_from_similar(ads: list[SavedAd]) -> list[int]:
    """Ads priced far from the same model within two years. Too few to compare flags nothing."""
    models: defaultdict[tuple[int, int], list[tuple[int, int, int]]] = defaultdict(list)
    for ad in ads:
        if ad.price is not None and _possible(ad.price):
            models[ad.make_id, ad.model_id].append((ad.ad_id, ad.year, ad.price))
    far: list[int] = []
    for group in models.values():
        for ad_id, year, price in group:
            similar = [
                other_price
                for other_id, other_year, other_price in group
                if other_id != ad_id and abs(other_year - year) <= SIMILAR_YEARS
            ]
            if len(similar) >= FEWEST_SIMILAR:
                middle = median(similar)
                if not middle * LOWEST_SHARE <= price <= middle * HIGHEST_SHARE:
                    far.append(ad_id)
    return far


def _repeats(ads: list[SavedAd]) -> set[int]:
    """Ads for a car that a newer ad also offers. The newest one stays."""
    cars: defaultdict[tuple[int, int, int, int], list[SavedAd]] = defaultdict(list)
    for ad in ads:
        if ad.mileage is not None and ad.mileage >= REAL_MILEAGE:
            cars[ad.make_id, ad.model_id, ad.year, ad.mileage].append(ad)
    repeats: set[int] = set()
    for group in cars.values():
        sellers: list[tuple[set[str], set[int]]] = []  # What names them, and their ads.
        for ad in group:
            marks, ids = _marks(ad), {ad.ad_id}
            linked = [seller for seller in sellers if seller[0] & marks]
            sellers = [seller for seller in sellers if not seller[0] & marks]
            for other_marks, other_ids in linked:
                marks, ids = marks | other_marks, ids | other_ids
            sellers.append((marks, ids))
        for _, ids in sellers:
            repeats |= ids - {max(ids)}
    return repeats


def _marks(ad: SavedAd) -> set[str]:
    phones = {f"phone {phone}" for phone in json.loads(ad.phones) if phone}
    stock = re.findall(STOCK_NUMBER, ad.description or "", re.IGNORECASE)
    dealer = {f"dealer {ad.dealer_id}"} if ad.dealer_id else set[str]()  # 0 is a private seller.
    return phones | dealer | {f"stock {number.upper()}" for number in stock}


def summary(ads: list[CleanAd]) -> str:
    """How many ads each rule left out. One ad can break several rules."""
    counted = [ad for ad in ads if ad.counts]

    def lines(among: list[CleanAd], reasons: tuple[Reason, ...]) -> list[str]:
        return [_line(sum(reason in ad.reasons for ad in among), reason) for reason in reasons]

    new_blank = sum(ad.mileage is None and ad.condition == "Nuevo" for ad in counted)
    return "\n".join(
        [
            f"{len(ads)} ads saved, {len(counted)} counted",
            "\nNot counted at all",
            *lines(ads, NOT_COUNTED),
            "\nCounted, but left out of prices",
            *lines(counted, NO_PRICE_MATH),
            _line(sum(ad.price_counts for ad in ads), "ads left with a price"),
            "\nCounted, but left out of mileage",
            *lines(counted, NO_MILEAGE_MATH),
            _line(new_blank, "new with no mileage"),
            _line(sum(ad.mileage_counts for ad in ads), "ads left with mileage"),
        ]
    )


def _line(count: int, text: str) -> str:
    return f"{count:7}  {text}"
