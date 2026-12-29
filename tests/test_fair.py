"""A typical asking price for one car, from made-up ads with known answers."""

from pathlib import Path
from typing import Any

import pytest
from test_clean import database

from car_market.clean import CleanAd, clean_ads
from car_market.fair import FEWEST_SIMILAR_ADS, FairPrice, UnknownModelError, fair_price
from car_market.market import PriceRange

COROLLA = {"make_id": 49, "model_id": 717, "title": "Toyota Corolla 2020", "year": 2020}
NO_PRICE = PriceRange(0, None, None, None)


def ads(folder: Path, *made_up: dict[str, Any]) -> list[CleanAd]:
    return clean_ads(database(folder, *(COROLLA | ad for ad in made_up)))


def ask(saved: list[CleanAd], **car: Any) -> FairPrice:
    asked: dict[str, Any] = {"make": "Toyota", "model": "Corolla", "year": 2020, "mileage": 50_000}
    return fair_price(saved, **(asked | car))


def same_car(count: int, **ad: Any) -> list[dict[str, Any]]:
    """Ads from $20,000 up in steps of $100, all with about 50,000 miles."""
    return [{"price": 20_000 + 100 * n, "mileage": 50_000 + n} | ad for n in range(count)]


def test_dealer_private_and_both_together(tmp_path: Path) -> None:
    dealer = same_car(9, dealer_id=7)
    private = [
        ad | {"price": ad["price"] - 3_000, "mileage": 50_000 - n - 1}
        for n, ad in enumerate(same_car(9))
    ]
    found = ask(ads(tmp_path, *dealer, *private))
    assert found.dealer.ads == found.private.ads == 9
    assert found.together.ads == 18
    assert found.dealer.middle is not None
    assert found.private.middle is not None
    assert found.dealer.middle > found.private.middle


def test_each_ad_is_moved_to_the_year_and_mileage_asked_for(tmp_path: Path) -> None:
    """Each year newer is worth 10% more, and each 10,000 miles 5% less. So every ad says the
    same about one car, whatever its own year and mileage."""
    made_up = [
        {
            "year": year,
            "mileage": mileage,
            "price": round(20_000 * 1.1 ** (year - 2020) * 0.95 ** ((mileage - 50_000) / 10_000)),
        }
        for year in (2019, 2020, 2021, 2022)
        for mileage in (20_000, 45_000, 80_000)
    ]
    saved = ads(tmp_path, *made_up)
    cars: list[tuple[dict[str, int], int]] = [
        ({}, 20_000),
        ({"year": 2021}, 22_000),
        ({"mileage": 30_000}, 22_161),
        ({"year": 2021, "mileage": 70_000}, 19_855),
    ]
    for car, price in cars:
        found = ask(saved, **car)
        assert found.together.ads == 9
        for shown in (found.together.low, found.together.middle, found.together.high):
            assert shown == pytest.approx(price, abs=3)


def test_more_miles_never_ask_for_more(tmp_path: Path) -> None:
    """In a few ads the ones with more miles can happen to cost more. That is chance."""
    made_up = [{"mileage": 20_000 + 5_000 * n, "price": 15_000 + 300 * n} for n in range(10)]
    saved = ads(tmp_path, *made_up)
    few, many = ask(saved, mileage=20_000), ask(saved, mileage=60_000)
    assert few.together == many.together


def test_too_few_ads_show_a_count_and_no_price(tmp_path: Path) -> None:
    fewest = FEWEST_SIMILAR_ADS
    found = ask(ads(tmp_path / "a", *same_car(fewest - 1)))
    assert found.together == PriceRange(fewest - 1, None, None, None)
    assert f"Too few ads for a price. It takes {fewest}" in found.notes()
    found = ask(ads(tmp_path / "b", *same_car(fewest)))
    assert found.together.middle == 20_350
    assert found.dealer == NO_PRICE


def test_the_trim_is_used_only_with_enough_ads_of_it(tmp_path: Path) -> None:
    le = same_car(8, title="Toyota Corolla LE 2020")
    xse = [
        ad | {"price": ad["price"] + 9_000, "mileage": ad["mileage"] + 100}
        for ad in same_car(3, title="Toyota Corolla XSE 2020")
    ]
    saved = ads(tmp_path, *le, *xse)
    found = ask(saved, trim="le")
    assert (found.trim, found.together.ads) == ("LE", 8)
    assert "Only LE ads" in found.notes()
    found = ask(saved, trim="XSE")
    assert (found.trim, found.together.ads) == (None, 11)
    assert "Only 3 ads say XSE, so this is every trim together" in found.notes()


def test_ads_left_out_are_counted_by_reason(tmp_path: Path) -> None:
    good = same_car(8)
    saved = ads(
        tmp_path,
        *good,
        {"price": None},
        {"price": 1},
        {"mileage": None},
        {"condition": "Nuevo"},
        {"condition": None},
        good[0] | {"phones": '["7875550001"]'},  # The same car as the first ad.
        {"year": 2018},  # Another year, so it was never similar.
    )
    found = ask(saved)
    assert found.together.ads == 8
    assert found.left_out == {
        "repeat of another ad": 1,
        "no price": 1,
        "price looks wrong": 1,
        "no mileage, and not marked new": 1,
        "not marked used": 2,
    }
    assert "6 ads left out" in found.notes()


def test_a_mileage_unlike_any_ad_is_pointed_out(tmp_path: Path) -> None:
    saved = ads(tmp_path, *same_car(8))
    assert "no similar ad has" not in ask(saved, mileage=50_003).notes()
    assert "no similar ad has so many miles" in ask(saved, mileage=150_000).notes()
    assert "no similar ad has so few miles" in ask(saved, mileage=2_000).notes()


def test_it_says_these_are_asking_prices(tmp_path: Path) -> None:
    assert "asking prices" in ask(ads(tmp_path, *same_car(8))).notes()


def test_names_can_be_typed_in_any_case_but_must_exist(tmp_path: Path) -> None:
    saved = ads(tmp_path, *same_car(8))
    assert ask(saved, make="TOYOTA", model=" corolla ").together.ads == 8
    with pytest.raises(UnknownModelError, match="no ads for Toyota Corola"):
        ask(saved, model="Corola")


def test_a_trim_that_is_not_in_the_list_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(UnknownModelError, match="LE, XLE"):
        ask(ads(tmp_path, *same_car(8)), trim="Platinum")


@pytest.mark.parametrize("mileage", [-1, 900_000])
def test_a_mileage_that_makes_no_sense_is_an_error(tmp_path: Path, mileage: int) -> None:
    with pytest.raises(ValueError, match="mileage"):
        ask(ads(tmp_path, *same_car(8)), mileage=mileage)
