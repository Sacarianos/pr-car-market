"""The counts and prices the notebook shows. Every ad here is made up."""

from pathlib import Path
from typing import Any

import pytest
from test_clean import database

from car_market.clean import CleanAd, clean_ads
from car_market.market import PriceRange, count_models, missing, price_range, seller_prices
from car_market.store import StoreError

DEALER = {"dealer_id": 7}
NEW = {"condition": "Nuevo", "mileage": None}


def ads(folder: Path, *changes: dict[str, Any]) -> list[CleanAd]:
    return clean_ads(database(folder, *changes))


def test_models_are_counted_by_condition_and_seller(tmp_path: Path) -> None:
    ram = {"make_id": 2, "make": "RAM", "model_id": 20, "model": "1500"}
    saved = ads(tmp_path, ram, {}, DEALER, DEALER | NEW, DEALER | {"condition": None})
    corolla, other = count_models(saved)
    assert (corolla.make, corolla.model, corolla.ads) == ("Toyota", "Corolla", 4)
    assert (corolla.used, corolla.new, corolla.condition_unknown) == (2, 1, 1)
    assert (corolla.dealer, corolla.private) == (3, 1)
    assert (other.make, other.model, other.ads) == ("RAM", "1500", 1)


def test_ads_that_do_not_count_are_not_in_the_model_counts(tmp_path: Path) -> None:
    repeat = {"mileage": 90_000, "phones": '["7875550101"]'}
    saved = ads(tmp_path, repeat, repeat, {"vehicle_type_id": 2}, {"vehicle_type_id": None})
    assert [model.ads for model in count_models(saved)] == [1]


def test_an_ad_without_a_price_still_counts_for_its_model(tmp_path: Path) -> None:
    assert [model.ads for model in count_models(ads(tmp_path, {"price": None}))] == [1]


def test_price_range_is_the_middle_half() -> None:
    assert price_range([50, 10, 40, 20, 30]) == PriceRange(ads=5, low=20, middle=30, high=40)


def test_price_range_rounds_to_whole_dollars() -> None:
    assert price_range([10, 11, 20, 21, 30, 31]) == PriceRange(6, 13, 20, 28)


@pytest.mark.parametrize("prices", [[], [1], [1, 2, 3, 4]])
def test_too_few_prices_give_a_count_and_no_range(prices: list[int]) -> None:
    assert price_range(prices) == PriceRange(len(prices), None, None, None)


def test_dealer_and_private_prices_sit_side_by_side(tmp_path: Path) -> None:
    dealer = [DEALER | {"price": price, "year": 2020} for price in range(20_000, 25_000, 1_000)]
    private = [{"price": price, "year": 2019} for price in range(10_000, 15_000, 1_000)]
    (row,) = seller_prices(ads(tmp_path, *dealer, *private))
    assert (row.make, row.model, row.year) == ("Toyota", "Corolla", None)
    assert row.dealer == PriceRange(5, 21_000, 22_000, 23_000)
    assert row.private == PriceRange(5, 11_000, 12_000, 13_000)
    assert (row.dealer_year, row.private_year) == (2020, 2019)


def test_prices_can_be_split_by_year(tmp_path: Path) -> None:
    saved = ads(tmp_path, {"year": 2019}, DEALER | {"year": 2018}, {"year": 2018})
    rows = seller_prices(saved, by_year=True)
    assert [(row.year, row.dealer.ads, row.private.ads) for row in rows] == [
        (2018, 1, 1),
        (2019, 0, 1),
    ]
    assert rows[1].dealer_year is None


@pytest.mark.parametrize(
    "changes", [NEW, {"condition": None}, {"price": None}, {"price": 18}, {"vehicle_type_id": 2}]
)
def test_only_used_cars_with_a_clean_price_are_compared(
    tmp_path: Path, changes: dict[str, Any]
) -> None:
    assert seller_prices(ads(tmp_path, changes)) == []


def test_models_with_the_most_prices_come_first(tmp_path: Path) -> None:
    other = {"make_id": 2, "make": "Acura", "model_id": 20, "model": "ILX"}
    rows = seller_prices(ads(tmp_path, other, {}, DEALER))
    assert [row.model for row in rows] == ["Corolla", "ILX"]


def test_missing_counts_blank_fields_in_every_saved_ad(tmp_path: Path) -> None:
    db = database(
        tmp_path,
        {"town": "Camuy", "phones": "[]"},
        {"town": "Camuy", "phones": '[""]', "price": None, "vehicle_type_id": 2},
        {"mileage": None},
    )
    found = missing(db)
    assert (found["town"], found["phones"], found["price"], found["mileage"]) == (1, 2, 1, 1)
    assert found["description"] == 3
    assert "price_note" not in found  # Only some sellers write one, so blank is normal.


def test_missing_refuses_an_old_database(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(tmp_path / "old.db")) as connection:
        connection.execute("CREATE TABLE ads (ad_id INTEGER)")
    with pytest.raises(StoreError):
        missing(tmp_path / "old.db")


def test_a_middle_year_between_two_years_is_not_rounded(tmp_path: Path) -> None:
    (row,) = seller_prices(ads(tmp_path, {"year": 2018}, {"year": 2019}))
    assert row.private_year == 2018.5
