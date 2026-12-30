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
    assert f"No price. Only {fewest - 1} similar ads. It takes {fewest}." in found.notes()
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
    assert "Only 3 XSE ads. It takes 8. So this is every trim together." in found.notes()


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


@pytest.mark.parametrize(
    ("car", "why"),
    [
        ({"mileage": 150_000}, "No similar ad has so many miles. The most is 50,007"),
        ({"mileage": 2_000}, "No similar ad has so few miles. The fewest is 50,000"),
        ({"year": 2021}, "No similar ad is from 2021 or newer"),
        ({"year": 2019}, "No similar ad is from 2019 or older"),
    ],
)
def test_no_price_past_the_years_and_miles_of_the_ads(
    tmp_path: Path, car: dict[str, int], why: str
) -> None:
    """These ads are a mile apart and $100 cheaper each. That says nothing about 100,000 miles."""
    made_up = [{"price": 20_000 - 100 * n, "mileage": 50_000 + n} for n in range(8)]
    found = ask(ads(tmp_path, *made_up), **car)
    assert found.together == PriceRange(8, None, None, None)
    assert why in found.notes()


def test_a_year_between_two_others_has_a_price(tmp_path: Path) -> None:
    older = same_car(4, year=2019)
    newer = [ad | {"mileage": ad["mileage"] + 10} for ad in same_car(4, year=2021)]
    assert ask(ads(tmp_path, *older, *newer), mileage=50_005).together.middle is not None


def test_every_trim_is_used_when_the_ads_of_one_trim_do_not_reach(tmp_path: Path) -> None:
    le = same_car(8, title="Toyota Corolla LE 2020")
    others = [ad | {"mileage": ad["mileage"] + 40_000} for ad in same_car(8)]
    found = ask(ads(tmp_path, *le, *others), trim="LE", mileage=80_000)
    assert (found.trim, found.together.ads) == (None, 16)
    assert "No LE ad has so many miles" in found.notes()


def test_the_notes_say_when_year_or_miles_changed_nothing(tmp_path: Path) -> None:
    """In these ads, newer cars cost less and more miles cost more. That is chance."""
    made_up = [
        {"year": 2019 + n % 3, "mileage": 40_000 + 3_000 * n, "price": 20_000 - 2_000 * (n % 3)}
        for n in range(9)
    ]
    found = ask(ads(tmp_path / "a", *made_up))
    assert "Newer cars don't ask for more in these ads" in found.notes()
    rising = [{"mileage": 45_000 + 1_000 * n, "price": 15_000 + 300 * n} for n in range(10)]
    found = ask(ads(tmp_path / "b", *rising))
    assert "More miles don't ask for less in these ads" in found.notes()
    falling = [{"mileage": 45_000 + 1_000 * n, "price": 18_000 - 300 * n} for n in range(10)]
    assert "in these ads" not in ask(ads(tmp_path / "c", *falling)).notes()


def test_miles_still_count_when_the_newer_cars_have_more(tmp_path: Path) -> None:
    cars = [
        *((2019, 20_000, 20_000), (2019, 30_000, 20_500), (2019, 25_000, 20_100)),
        *((2020, 40_000, 17_000), (2020, 50_000, 17_500), (2021, 60_000, 17_000)),
        *((2021, 70_000, 17_200), (2021, 65_000, 17_100)),
    ]
    saved = ads(tmp_path, *({"year": y, "mileage": m, "price": p} for y, m, p in cars))
    few, many = ask(saved, mileage=20_000).together, ask(saved, mileage=70_000).together
    assert few.middle is not None
    assert many.middle is not None
    assert few.middle > many.middle


OUTLANDER = {"make_id": 35, "make": "Mitsubishi", "model_id": 1198, "model": "Outlander"}


def test_the_two_outlanders_are_never_compared(tmp_path: Path) -> None:
    big = same_car(8, title="Mitsubishi Outlander SE 2020", **OUTLANDER)
    small = [
        ad | {"price": ad["price"] - 5_000, "mileage": ad["mileage"] + 100}
        for ad in same_car(8, title="Mitsubishi Outlander Sport SE 2020", **OUTLANDER)
    ]
    saved = ads(tmp_path, *big, *small)
    car = {"make": "Mitsubishi", "model": "Outlander", "mileage": 50_002}
    found = ask(saved, **car)
    assert (found.together.ads, found.left_out) == (8, {"another car, the Outlander Sport": 8})
    found = ask(saved, **(car | {"mileage": 50_102, "trim": "sport"}))
    assert (found.together.ads, found.left_out) == (8, {"another car, the bigger Outlander": 8})
    assert ask(saved, **(car | {"mileage": 50_102, "trim": "Sport SE"})).trim == "SPORT SE"


def test_an_ad_that_could_be_either_outlander_is_left_out_of_both(tmp_path: Path) -> None:
    big = same_car(7, title="Mitsubishi Outlander 2020", **OUTLANDER)
    two_trims = same_car(1, title="Mitsubishi Outlander SEL y ES 2020", **OUTLANDER)
    small = same_car(7, title="Mitsubishi Outlander Sport 2020", **OUTLANDER)
    small_two_trims = same_car(1, title="Mitsubishi Outlander Sport SE, ES 2020", **OUTLANDER)
    either = same_car(
        3,
        title="Mitsubishi Outlander Sport 2020",
        description="Mitsubishi Outlander SE 2020 como nueva",
        **OUTLANDER,
    )
    saved = ads(tmp_path, *big, *two_trims, *small, *small_two_trims, *either)
    car = {"make": "Mitsubishi", "model": "Outlander", "mileage": 50_002}
    not_clear = {"Outlander or Outlander Sport, not clear": 3}
    found = ask(saved, **car)
    assert found.together.ads == 8
    assert found.left_out == {"another car, the Outlander Sport": 8} | not_clear
    found = ask(saved, **car, trim="Sport")
    assert found.together.ads == 8
    assert found.left_out == {"another car, the bigger Outlander": 8} | not_clear


def test_asking_for_the_outlander_sport_takes_every_trim_of_it(tmp_path: Path) -> None:
    plain = same_car(8, title="Mitsubishi Outlander Sport 2020", **OUTLANDER)
    se = same_car(9, title="Mitsubishi Outlander Sport SE 2020", **OUTLANDER)
    car = {"make": "Mitsubishi", "model": "Outlander", "mileage": 50_002}
    found = ask(ads(tmp_path, *plain, *se), **car, trim="sport")
    assert (found.trim, found.together.ads) == (None, 17)
    assert "Only Outlander Sport ads, every trim together." in found.notes()


BRONCO = {"make_id": 18, "make": "Ford", "model_id": 966, "model": "Bronco"}


def test_the_two_broncos_are_never_compared(tmp_path: Path) -> None:
    big = same_car(8, title="Ford Bronco 2020", description="Motor 2.7L V6", **BRONCO)
    small = [
        ad | {"price": ad["price"] - 5_000, "mileage": ad["mileage"] + 100}
        for ad in same_car(8, title="Ford Bronco Sport Big Bend 2020", **BRONCO)
    ]
    saved = ads(tmp_path, *big, *small)
    car = {"make": "Ford", "model": "Bronco", "mileage": 50_002}
    found = ask(saved, **car)
    assert (found.together.ads, found.left_out) == (8, {"another car, the Bronco Sport": 8})
    assert "may lean high" in found.notes()
    found = ask(saved, **(car | {"mileage": 50_102, "trim": "sport"}))
    assert (found.together.ads, found.left_out) == (8, {"another car, the bigger Bronco": 8})
    assert "Only Bronco Sport ads, every trim together." in found.notes()
    assert "may lean high" not in found.notes()


def test_an_ad_that_only_says_bronco_is_left_out_of_both(tmp_path: Path) -> None:
    """Many sellers of a Sport write only Bronco, so a plain name proves nothing."""
    plain = same_car(3, title="Ford Bronco Big Bend 2020", **BRONCO)
    saved = ads(tmp_path, *plain)
    for trim in (None, "Sport"):
        found = ask(saved, make="Ford", model="Bronco", trim=trim)
        assert (found.together.ads, found.left_out) == (0, {"Bronco or Bronco Sport, not clear": 3})


def test_sport_is_still_a_trim_of_other_models(tmp_path: Path) -> None:
    rav4 = {"model_id": 709, "model": "RAV4"}
    sport = same_car(8, title="Toyota RAV4 Sport 2020", **rav4)
    le = same_car(8, title="Toyota RAV4 LE 2020", **rav4)
    found = ask(ads(tmp_path, *sport, *le), model="RAV4", mileage=50_002, trim="Sport")
    assert (found.trim, found.together.ads) == ("SPORT", 8)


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
