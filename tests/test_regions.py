"""The same car in each region, from made-up ads with known answers."""

import json
from collections import defaultdict
from dataclasses import replace
from random import Random
from typing import Any

import pytest
from us_fakes import local

from car_market.clean import CleanAd, Reason
from car_market.regions import FEWEST_SELLERS, Region, compare_regions

YARIS = (49, 5, "Toyota", "Yaris")


def ads(town: str | None, count: int, start: int, price: float = 20_000, **ad: Any):
    """Dealers of their own, each with one car. The prices go up to 3% over and under `price`."""
    made: list[CleanAd] = []
    random = Random(start)
    for n in range(count):
        one: dict[str, Any] = {
            "mileage": 30_000 + 1_000 * (n % 20),
            "price": round(price * random.uniform(0.97, 1.03)),
            "dealer_id": start + n,
        }
        made.append(replace(local(ad_id=start + n, **(one | ad)), town=town))
    return made


def regions(*groups: list[CleanAd]) -> dict[str, Region]:
    every = [ad for group in groups for ad in group]
    models: defaultdict[tuple[int, int], list[CleanAd]] = defaultdict(list)
    for ad in every:
        models[ad.make_id, ad.model_id].append(ad)
    return {region.region: region for region in compare_regions(models.values(), every)}


def shown(region: Region) -> tuple[float, float, float]:
    """The difference between the two ends of its margin."""
    low, middle, high = region.margin_low, region.difference, region.margin_high
    assert low is not None and middle is not None and high is not None
    return low, middle, high


def price(region: Region) -> int:
    assert region.middle is not None
    return region.middle


def test_the_same_price_everywhere_is_about_the_same() -> None:
    found = regions(ads("San Juan", 120, 1000), ads("Ponce", 40, 2000))
    assert set(found) == {"Metro", "Norte", "Oeste", "Sur", "Este", "Centro"}
    sur = found["Sur"]
    assert (sur.ads, sur.counts_as) == (40, "same")
    assert price(sur) == pytest.approx(20_000, abs=200)
    assert sur.difference == pytest.approx(0, abs=0.5)


def test_a_region_that_asks_more_and_one_that_asks_less() -> None:
    found = regions(
        ads("San Juan", 200, 1000),
        ads("Mayagüez", 40, 2000, price=21_000),
        ads("Ponce", 40, 3000, price=19_000),
    )
    oeste, sur = found["Oeste"], found["Sur"]
    assert oeste.difference == pytest.approx(5, abs=0.6) and oeste.counts_as == "more"
    assert sur.difference == pytest.approx(-5, abs=0.6) and sur.counts_as == "less"
    for region in (oeste, sur):
        low, middle, high = shown(region)
        assert low <= middle <= high


def test_newer_and_pricier_cars_do_not_make_a_region_expensive() -> None:
    """The reason for all of this: Ponce sells the expensive model, for the usual price."""
    found = regions(
        ads("San Juan", 100, 1000, car=YARIS, price=12_000),
        ads("San Juan", 40, 2000),
        ads("Ponce", 60, 3000),
    )
    assert price(found["Sur"]) > 19_000 and price(found["Metro"]) < 13_000
    assert found["Sur"].counts_as == found["Metro"].counts_as == "same"


def test_cars_with_more_miles_are_compared_at_their_own_miles() -> None:
    def falling(town: str, count: int, start: int, miles: int) -> list[CleanAd]:
        """Every 10,000 miles take 10% off, for everyone."""
        made = ads(town, count, start)
        return [
            replace(ad, mileage=miles + 1_000 * (n % 40), price=round(30_000 * 0.9**at))
            for n, ad in enumerate(made)
            for at in [(miles + 1_000 * (n % 40)) / 10_000]
        ]

    found = regions(falling("San Juan", 120, 1000, 20_000), falling("Ponce", 40, 2000, 45_000))
    assert price(found["Sur"]) < price(found["Metro"])
    assert found["Sur"].difference == pytest.approx(0, abs=0.2)


def test_a_small_difference_is_about_the_same_however_sure_it_is() -> None:
    found = regions(ads("San Juan", 600, 1000), ads("Ponce", 200, 5000, price=20_300))
    low, middle, _ = shown(found["Sur"])
    assert low > 0 and middle < 2
    assert found["Sur"].counts_as == "same"


@pytest.mark.parametrize(("asked", "side"), [(22_000, "more"), (18_000, "less")])
@pytest.mark.parametrize("seller", [{}, {"dealer_id": 0}], ids=["dealers", "owners"])
def test_one_seller_with_many_ads_is_one_opinion(
    seller: dict[str, int], asked: int, side: str
) -> None:
    """Most of Ponce's ads ask another price. It matters if that is 90 sellers or only one."""
    usual = ads("San Juan", 400, 1000, **seller), ads("Ponce", 68, 2000, **seller)
    many = ads("Ponce", 90, 3000, price=asked, **seller)
    one = [
        replace(ad, dealer_id=7) if seller == {} else replace(ad, phones='["", "1"]') for ad in many
    ]
    apart, together = regions(*usual, many)["Sur"], regions(*usual, one)["Sur"]
    assert (apart.difference, apart.ads) == (together.difference, together.ads)
    assert apart.counts_as == side
    low, _, high = shown(together)
    assert low < 0 < high and together.counts_as == "same"


def phones(ad: CleanAd, *listed: str) -> CleanAd:
    return replace(ad, dealer_id=0, phones=json.dumps(listed))


@pytest.mark.parametrize("step", [1, -1], ids=["in order", "backwards"])
def test_an_owner_whose_ads_share_phones_is_one_seller(step: int) -> None:
    """Each ad shares a phone with the next one only, so the first and the last share none."""
    usual = ads("San Juan", 400, 1000, dealer_id=0), ads("Ponce", 68, 2000, dealer_id=0)
    many = ads("Ponce", 90, 3000, price=22_000, dealer_id=0)
    chain = [phones(ad, str(500 + n), str(501 + n)) for n, ad in enumerate(many)][::step]
    same = [phones(ad, "500") for ad in many][::step]
    chained, alike = regions(*usual, chain)["Sur"], regions(*usual, same)["Sur"]
    low, _, high = shown(chained)
    assert low < 0 < high and chained.counts_as == alike.counts_as == "same"
    assert regions(ads("San Juan", 90, 1000, dealer_id=0), chain)["Sur"].difference is None


def test_an_ad_of_another_model_can_show_that_two_owners_are_one() -> None:
    island = ads("San Juan", 90, 1000, dealer_id=0)
    ponce = [
        phones(ad, str(500 + n))
        for n, ad in enumerate(ads("Ponce", FEWEST_SELLERS, 2000, dealer_id=0))
    ]
    yaris = ads("San Juan", 1, 3000, car=YARIS)[0]
    assert regions(island, ponce, [phones(yaris, "500", "900")])["Sur"].difference is not None
    assert regions(island, ponce, [phones(yaris, "501", "500")])["Sur"].difference is None


def test_dealers_that_share_a_phone_are_still_different_dealers() -> None:
    ponce = [replace(ad, phones='["500"]') for ad in ads("Ponce", FEWEST_SELLERS, 2000)]
    assert regions(ads("San Juan", 90, 1000), ponce)["Sur"].difference is not None


def test_the_prices_it_is_compared_with_can_be_luck_too() -> None:
    """Ponce has 90 sellers that agree. The others are many sellers, or 6 that don't."""
    ponce = ads("Ponce", 90, 2000, price=21_000)
    levels = [18_600, 19_000, 19_600, 20_400, 21_600, 22_000]
    many = [ads("San Juan", 60, 3000 + 100 * n, price=price) for n, price in enumerate(levels)]
    few = [[replace(ad, dealer_id=n + 1) for ad in group] for n, group in enumerate(many)]
    sure, unsure = regions(ponce, *many)["Sur"], regions(ponce, *few)["Sur"]
    assert sure.difference == unsure.difference
    (low, _, high), (lower, _, higher) = shown(sure), shown(unsure)
    assert higher - lower > 2 * (high - low)


def test_dealers_are_compared_with_dealers() -> None:
    """Owners ask less everywhere, and Ponce only has owners."""
    found = regions(
        ads("San Juan", 100, 1000),
        ads("San Juan", 40, 2000, price=17_000, dealer_id=0),
        ads("Ponce", 60, 3000, price=17_000, dealer_id=0),
    )
    assert found["Sur"].difference == pytest.approx(0, abs=0.5)
    assert found["Sur"].counts_as == "same"


def test_too_few_sellers_get_no_number() -> None:
    few, enough = FEWEST_SELLERS - 1, FEWEST_SELLERS
    found = regions(ads("San Juan", 90, 1000), ads("Ponce", few, 2000), ads("Lares", enough, 3000))
    assert found["Sur"] == Region("Sur", few, None, None, None, None, None)
    assert found["Centro"].difference is not None
    one_dealer = ads("Ponce", 200, 2000, dealer_id=7)
    assert regions(ads("San Juan", 90, 1000), one_dealer)["Sur"].difference is None
    assert found["Este"] == Region("Este", 0, None, None, None, None, None)


def test_only_ads_that_can_be_compared_count() -> None:
    others = ads("San Juan", 90, 1000)
    odd = [
        *ads("Ponce", 1, 2000, condition="Nuevo"),
        *ads("Ponce", 1, 2001, reasons=(Reason.NO_MILEAGE,)),
        *ads("Ponce", 1, 2002, reasons=(Reason.PRICE,)),
        *ads("Ponce", 1, 2003, car=YARIS),  # No similar ads.
        *ads("Ponce", 1, 2004, mileage=400_000),  # Far past the miles of its similar ads.
        *ads("Ponce", 1, 2005, year=2015),
        *ads("Ponce", 1, 2008, year=2022),  # No similar ad is as old.
        *ads("Orlando", 1, 2006),
        *ads(None, 1, 2007),
    ]
    found = regions(others, odd)
    assert {name: region.ads for name, region in found.items() if region.ads} == {"Metro": 90}


def test_the_same_ads_always_give_the_same_margin() -> None:
    groups = ads("San Juan", 100, 1000), ads("Ponce", 60, 2000, price=20_700)
    assert regions(*groups) == regions(*reversed(groups))
