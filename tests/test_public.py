"""The numbers that go public, from made-up ads with known answers."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from test_clean import database
from us_fakes import local

from car_market.clean import CleanAd, Reason, clean_ads
from car_market.public import (
    COLUMNS,
    Numbers,
    PublicDataError,
    Row,
    check,
    public_numbers,
    slug_of,
)
from car_market.towns import REGION_OF, REGIONS
from car_market.us_gap import UsAd

US_ON = date(2026, 12, 1)
RAV4 = (49, 709, "Toyota", "Rav4")
BRONCO = (18, 966, "Ford", "Bronco")
RAPTOR = (18, 1473, "Ford", "Raptor")
F_150 = (18, 982, "Ford", "F-150")
X5 = (7, 5, "BMW", "BMW X5")


def cars(count: int, start: int = 1, **ad: Any) -> list[CleanAd]:
    """From $20,000 up in steps of $1,000, and from 30,000 miles up in steps of 5,000."""
    made: list[CleanAd] = []
    for n in range(count):
        rising: dict[str, Any] = {"price": 20_000 + 1_000 * n, "mileage": 30_000 + 5_000 * n}
        rising.update(ad)
        made.append(local(ad_id=start + n, **rising))
    return made


def us_cars(count: int = 10, model: str = "Corolla", trim: str = "LE", price: int = 20_000):
    make = "Ford" if model == "F-150" else "Toyota"
    return [
        UsAd(n, make, model, trim, 2023, price, 20_000 + 10_000 * n, "gas", None, 4)
        for n in range(count)
    ]


def us_by_drive(four_wheel_price: int) -> list[UsAd]:
    """Ten that are 2WD for $20,000, and ten that are 4WD."""
    return [
        *(replace(ad, four_wheel=False) for ad in us_cars()),
        *(
            replace(ad, ad_id=ad.ad_id + 50, four_wheel=True)
            for ad in us_cars(price=four_wheel_price)
        ),
    ]


def tables(ads: list[CleanAd], us: list[UsAd] | None = None) -> dict[str, list[Row]]:
    return public_numbers(ads, us or us_cars(), US_ON).tables


def test_the_market_counts_used_ads_and_has_its_dates() -> None:
    ads = [*cars(3), local(ad_id=9, condition="Nuevo")]
    late = [replace(ad, last_seen="2026-12-30T03:30:00Z") for ad in ads]
    # Still December 29 in Puerto Rico.
    assert tables(late)["market"] == [{"ads": 3, "ads_on": "2026-12-29", "us_on": "2026-12-01"}]


def test_every_town_is_in_one_region_and_parts_of_a_town_count_for_it() -> None:
    assert len(REGION_OF) == 78 == sum(len(towns.split(",")) for towns in REGIONS.values())
    places = ["San Juan - Santurce", "San Juan", "Ponce", "Orlando", None]
    ads = [replace(ad, town=town) for ad, town in zip(cars(5), places, strict=True)]
    numbers = public_numbers(ads, us_cars(), US_ON)
    found = {row["town"]: (row["region"], row["ads"]) for row in numbers.tables["towns"]}
    assert (found["San Juan"], found["Ponce"], found["Lares"]) == (
        ("Metro", 2),
        ("Sur", 1),
        ("Centro", 0),
    )
    assert "Orlando" not in found
    assert "2 ads have no town of Puerto Rico, so no town counts them" in numbers.left_out


def test_every_region_has_its_result_of_the_day() -> None:
    ads = [
        replace(ad, town="Ponce", dealer_id=ad.ad_id)
        for n in range(4)
        for ad in cars(10, start=100 * n + 1)
    ]
    found = {row["region"]: row for row in tables(ads)["region_results"]}
    assert set(found) == set(REGIONS)
    assert found["Sur"] | {"margin_low": 0, "margin_high": 0, "difference": 0} == {
        "region": "Sur",
        "ads_on": "2026-12-28",
        "ads": 40,
        "middle": 24_500,
        "difference": 0,
        "margin_low": 0,
        "margin_high": 0,
        "counts_as": "same",
    }
    assert found["Este"]["ads"] == 0 and found["Este"]["difference"] is None


@pytest.mark.parametrize(
    "left_out",
    [{"reasons": (Reason.REPEAT,)}, {"reasons": (Reason.NOT_A_CAR,)}, {"condition": "Nuevo"}],
    ids=["repeat", "not a car", "new"],
)
def test_an_ad_left_out_can_show_that_two_owners_are_one(left_out: dict[str, Any]) -> None:
    """30 owners are just enough for a number, and 29 aren't."""
    owners = [
        replace(ad, town="Ponce", dealer_id=0, phones=f'["{ad.ad_id}"]')
        for n in range(3)
        for ad in cars(10, start=100 * n + 1)
    ]
    other = replace(local(ad_id=900, price=90_000, dealer_id=0, **left_out), town="Ponce")

    def sur(phones: str) -> Row:
        rows = tables([*owners, replace(other, phones=phones)])["region_results"]
        return next(row for row in rows if row["region"] == "Sur")

    apart, together = sur('["1", "900"]'), sur('["1", "2"]')
    assert (apart["ads"], apart["middle"], apart["counts_as"]) == (30, 24_500, "same")
    assert (together["ads"], together["middle"], together["counts_as"]) == (30, None, None)


def test_models_have_the_name_people_know() -> None:
    ads = [
        *cars(3, car=RAV4),
        *cars(2, start=10, car=X5),
        local(ad_id=20, car=(89, 3, "RAM", "2500")),
        local(ad_id=21, car=(5, 9, "Volvo", "Otro")),
    ]
    found = [(row["slug"], row["make"], row["model"], row["ads"]) for row in tables(ads)["models"]]
    assert found == [
        ("toyota-rav4", "Toyota", "RAV4", 3),
        ("bmw-x5", "BMW", "X5", 2),
        ("ram-2500", "Ram", "2500", 1),
    ]


def test_the_kind_of_body_is_right_where_the_site_files_a_pickup_as_a_car() -> None:
    ads = [
        local(ad_id=1, car=(18, 1670, "Ford", "Maverick")),
        replace(local(ad_id=2, car=RAV4), vehicle_type_id=13),
    ]
    bodies = {row["slug"]: row["body"] for row in tables(ads)["models"]}
    assert bodies == {"ford-maverick": "pickup", "toyota-rav4": "suv"}


def test_two_models_never_get_the_same_address() -> None:
    """The one the site added first keeps it, however many ads the other has."""
    ads = [
        *cars(1, car=(33, 5, "Mercedes Benz", "E 450")),
        *cars(3, start=10, car=(33, 8, "Mercedes Benz", "E-450")),
    ]
    numbers = public_numbers(ads, us_cars(), US_ON)
    (model,) = numbers.tables["models"]
    assert (model["slug"], model["model"], model["ads"]) == ("mercedes-benz-e-450", "E 450", 1)
    assert "Mercedes-Benz E-450 (3 ads) has the address of Mercedes-Benz E 450" in numbers.left_out


def test_addresses_are_like_the_ones_of_the_website() -> None:
    assert slug_of("Yunque Flamboyán") == "yunque-flamboyan"
    assert slug_of("Mazda Protegé (5)") == "mazda-protege-5"


def test_a_year_has_what_its_ads_ask() -> None:
    ads = [*cars(9), *cars(3, start=20, dealer_id=0)]
    (year,) = tables(ads)["model_years"]
    assert year["ads"] == 12
    # Dealers ask from $20,000 to $28,000, and the 3 owners from $20,000 to $22,000.
    assert (year["low"], year["high"]) == (21_000, 25_200)
    assert (year["dealer_ads"], year["dealer_price"]) == (9, 24_000)
    assert (year["owner_ads"], year["owner_price"]) == (3, None)


def test_the_lot_has_every_ad_in_one_of_12_steps() -> None:
    prices = [1_000, 20_000, 20_000, 21_000, 22_000, 23_000, 24_000, 24_000, 90_000]
    ads = [local(ad_id=n, price=price, mileage=30_000 + n) for n, price in enumerate(prices, 1)]
    (year,) = tables(ads)["model_years"]
    assert (year["low"], year["high"]) == (20_000, 24_000)
    assert (year["lot_under"], year["lot_over"]) == (17_000, 27_000)
    assert year["lot"] == [1, 0, 0, 0, 2, 1, 1, 3, 0, 0, 0, 1]


def test_ads_that_all_ask_the_same_still_have_a_lot() -> None:
    (year,) = tables(cars(8, price=20_000))["model_years"]
    assert (year["low"], year["high"]) == (20_000, 20_000)
    assert year["lot_under"] < 20_000 < year["lot_over"]
    assert sum(year["lot"]) == 8


def test_fewer_than_8_ads_have_no_price() -> None:
    found = tables(cars(7))
    (year,) = found["model_years"]
    assert (year["ads"], year["similar_ads"]) == (7, 7)
    blank = set(COLUMNS["model_years"]) - {
        *("slug", "year", "ads", "dealer_ads", "owner_ads", "similar_ads")
    }
    assert all(year[column] is None for column in blank)
    assert found["model_prices"] == []


def test_prices_stop_at_the_miles_the_ads_reach() -> None:
    """From 30,000 to 65,000 miles."""
    found = tables(cars(8, price=20_000))
    assert [row["miles"] for row in found["model_prices"]] == [30_000, 40_000, 50_000, 60_000]
    (year,) = found["model_years"]
    assert (year["fewest_miles"], year["most_miles"]) == (30_000, 65_000)


def test_the_usual_miles_are_those_of_that_year_and_not_of_its_neighbors() -> None:
    """Similar ads are up to a year apart, and a year more is about 10,000 miles more."""
    ads = [
        *cars(9, year=2023, mileage=None),
        *cars(9, start=20, year=2022, mileage=None),
        *cars(3, start=40, year=2024, mileage=None),
    ]
    own = {2024: 12_400, 2023: 25_500, 2022: 41_700}
    ads = [replace(ad, mileage=own[ad.year] + 100 * (ad.ad_id % 20)) for ad in ads]
    found = {row["year"]: row["usual_miles"] for row in tables(ads)["model_years"]}
    # 3 ads are too few to say what is usual, so 2024 also counts its similar ones.
    assert found == {2024: 26_000, 2023: 26_000, 2022: 42_000}


def test_the_usual_miles_stay_between_the_fewest_and_the_most() -> None:
    """Most ads of a new model can have the same few miles. Rounding can't go under those."""
    ads = [
        *cars(6, mileage=14_400),
        *cars(3, start=20, mileage=21_000),
    ]
    [year] = tables(ads)["model_years"]
    assert (year["fewest_miles"], year["usual_miles"]) == (14_400, 14_400)


def test_the_drops_are_what_miles_and_a_year_take_away() -> None:
    """Each year newer is worth 10% more, and each 10,000 miles 5% less."""
    ads = [
        local(
            ad_id=100 * year + miles,
            year=year,
            mileage=miles * 1_000,
            price=round(20_000 * 1.1 ** (year - 2023) * 0.95 ** (miles / 10 - 5)),
        )
        for year in (2022, 2023)
        for miles in (30, 40, 50, 60, 70)
    ]
    newer, older = tables(ads)["model_years"]
    assert (newer["year"], newer["similar_ads"]) == (2023, 10)
    # $22,200 at 30,000 miles and $18,000 at 70,000. A year older asks $18,200, and not $20,000.
    assert (newer["miles_drop"], newer["year_drop"]) == (4_200, 1_800)
    assert older["year_drop"] is None  # No ad is from the year before.


def test_a_drop_the_ads_cannot_show_is_missing_and_never_zero() -> None:
    """Here the newer cars and the ones with more miles don't ask for less."""
    ads = [*cars(9, year=2022), *cars(9, start=20, price=20_000, year=2023)]
    newer = tables(ads)["model_years"][0]
    assert (newer["fewest_miles"], newer["most_miles"]) == (30_000, 70_000)
    assert (newer["miles_drop"], newer["year_drop"]) == (None, None)


@pytest.mark.parametrize("step", [0, 1])
def test_a_drop_too_small_to_see_is_missing_too(step: int) -> None:
    """Rounding can leave almost nothing instead of exactly nothing."""
    ads = [
        local(ad_id=n, year=2023 - n % 2, price=19_995 - step * n, mileage=30_000 + 5_000 * n)
        for n in range(1, 14)
    ]
    newer = tables(ads)["model_years"][0]
    assert (newer["miles_drop"], newer["year_drop"]) == (None, None)


def test_a_model_that_lost_its_address_has_no_comparison_either() -> None:
    ads = [
        *cars(35, car=(48, 1, "Tesla", "Modelo Y")),
        *cars(35, start=50, car=(48, 2, "Tesla", "Model Y")),
    ]
    (row,) = tables(ads)["versus_us"]
    assert (row["slug"], row["no_gap_reason"]) == ("tesla-model-y", "versions_unknown")


def test_a_price_at_one_number_of_miles_has_no_drop() -> None:
    ads = [local(ad_id=n, price=30_000 - 500 * n, mileage=45_000 + 900 * n) for n in range(1, 10)]
    found = tables(ads)
    assert [row["miles"] for row in found["model_prices"]] == [50_000]
    assert found["model_years"][0]["miles_drop"] is None


@pytest.mark.parametrize("name", ["F#1", "Cee\u2019d", "320/325/330", "", "x" * 61, "¿?"])
def test_one_odd_name_leaves_out_its_model_and_nothing_else(name: str) -> None:
    odd = cars(2, start=50, car=(5, 8, "Kia", name))
    numbers = public_numbers([*cars(9), *odd], us_cars(), US_ON)
    assert [row["slug"] for row in numbers.tables["models"]] == ["toyota-corolla"]
    assert "2 ads of the site's model 8, make 5: its name can't go public" in numbers.left_out


@pytest.mark.parametrize("year", [0, 1899, 20222])
def test_an_impossible_year_is_left_out(year: int) -> None:
    numbers = public_numbers([*cars(9), local(ad_id=50, year=year)], us_cars(), US_ON)
    assert [row["year"] for row in numbers.tables["model_years"]] == [2023]
    assert "1 ads have an impossible year" in numbers.left_out


def test_a_price_never_rounds_to_zero() -> None:
    """An older one asks far less, and so does one with many miles. Both together ask about $9."""
    kinds = [(2016, 10, 40_000), (2016, 155, 600), (2015, 10, 600)]
    ads = [
        local(ad_id=100 * at + n, year=year, mileage=miles * 1_000 + n, price=price)
        for at, (year, miles, price) in enumerate(kinds)
        for n in range(1, 5)
    ]
    older = [row for row in tables(ads)["model_prices"] if row["year"] == 2015]
    assert (older[0]["miles"], older[0]["low"]) == (20_000, 400)  # $449 by hand.
    assert 0 < len(older) < 14
    assert all(row["low"] > 0 for row in older)


def test_the_plain_bronco_has_no_price_and_its_sport_does() -> None:
    """Most ads don't say which one they sell, and the ones that do are the pricier."""
    ads = [
        *cars(9, car=BRONCO, title="Ford Bronco Raptor"),
        *cars(9, start=20, car=BRONCO, title="Ford Bronco Sport"),
        *cars(2, start=40, car=BRONCO, title="Ford Bronco"),
    ]
    numbers = public_numbers(ads, us_cars(), US_ON)
    assert {row["slug"]: row["ads"] for row in numbers.tables["models"]} == {
        "ford-bronco": 9,
        "ford-bronco-sport": 9,
    }
    assert {row["slug"] for row in numbers.tables["model_years"]} == {"ford-bronco-sport"}
    assert "2 ads of Ford Bronco don't say which car it is" in numbers.left_out


def test_the_us_comparison_with_its_example() -> None:
    (row,) = tables(cars(9, price=24_000))["versus_us"]
    assert row == {
        "slug": "toyota-corolla",
        "gap": 20,
        "here_ads": 9,
        "us_ads": 10,
        "versions": ["LE"],
        "no_gap_reason": None,
        "no_drive_ads": None,
        "example_year": 2023,
        "example_version": "LE",
        "example_miles": 50_000,
        "example_here": 24_000,
        "example_us": 20_000,
        "example_here_ads": 9,
        "example_us_ads": 10,
    }


AWD = "Toyota Corolla LE AWD"


@pytest.mark.parametrize(
    ("silent", "stated", "four_wheel_price", "expected"),
    [
        (9, 0, 25_000, 9),  # 20% more against 2WD, and 4% less against 4WD.
        (9, 0, 20_850, 9),  # 20% and 15%
        (9, 0, 20_700, None),  # 20% and 16%
        (0, 9, 25_000, None),
        (9, 9, 25_000, 9),
        (9, 10, 25_000, None),  # Most ads say it.
        (7, 1, 25_000, None),  # Fewer than 8 ads can't prove it.
    ],
)
def test_a_model_says_how_many_ads_are_silent_about_a_drive_that_matters(
    silent: int, stated: int, four_wheel_price: int, expected: int | None
) -> None:
    ads = cars(silent, price=24_000) + cars(stated, start=50, price=24_100, title=AWD)
    (row,) = tables(ads, us_by_drive(four_wheel_price))["versus_us"]
    assert row["gap"] is not None
    assert row["no_drive_ads"] == expected


def test_a_drive_that_the_us_ads_cant_prove_is_not_sent() -> None:
    """Once, the number for 2WD came only from the ads that said AWD."""
    ads = cars(9, price=24_000) + cars(8, start=50, price=40_000, title=AWD)
    only_four = [ad for ad in us_by_drive(25_000) if ad.four_wheel]
    (row,) = tables(ads, only_four)["versus_us"]
    assert row["gap"] is not None
    assert row["no_drive_ads"] is None


def test_different_ads_never_prove_that_the_drive_matters() -> None:
    """Every LE in the US is 2WD and every SE is 4WD, so no ad can be compared with both."""
    ads = cars(9, price=24_000) + cars(9, start=50, price=24_100, title="Toyota Corolla SE")
    us = [
        *(replace(ad, four_wheel=False) for ad in us_cars()),
        *(
            replace(ad, ad_id=ad.ad_id + 50, four_wheel=True)
            for ad in us_cars(trim="SE", price=30_000)
        ),
    ]
    (row,) = tables(ads, us)["versus_us"]
    assert (row["here_ads"], row["no_drive_ads"]) == (18, None)


def test_a_model_without_a_comparison_says_why() -> None:
    few = cars(9, title="Toyota Corolla")  # No version.
    unknown = cars(30, start=100, car=X5)
    rows = {row["slug"]: row for row in tables([*few, *unknown])["versus_us"]}
    assert rows["toyota-corolla"]["no_gap_reason"] == "few_matches"
    assert rows["toyota-corolla"]["here_ads"] == 0
    assert rows["bmw-x5"]["no_gap_reason"] == "versions_unknown"
    assert all(row["gap"] is None and row["example_here"] is None for row in rows.values())


def test_an_example_never_tells_another_story_than_its_model() -> None:
    """Most ads ask three times more. The one year with enough for an example asks the same."""
    ads = [
        *cars(8, price=20_000, mileage=50_000, year=2023),
        *cars(4, start=20, price=60_000, mileage=50_000, year=2020),
        *cars(5, start=30, price=60_000, mileage=50_000, year=2026),
    ]
    ads = [replace(ad, mileage=50_000 + ad.ad_id) for ad in ads]
    us = [
        replace(ad, ad_id=100 * year + ad.ad_id, year=year)
        for year in (2020, 2023, 2026)
        for ad in us_cars(12)
    ]
    (row,) = tables(ads, us)["versus_us"]
    assert row["gap"] == 200
    assert row["example_year"] is None


def test_the_raptor_is_compared_by_itself() -> None:
    ads = [
        *cars(9, car=F_150, title="Ford F-150 XLT", price=22_000),
        *cars(9, start=20, car=RAPTOR, title="Ford Raptor", price=80_000),
    ]
    raptors = [
        replace(ad, ad_id=ad.ad_id + 50) for ad in us_cars(10, "F-150", "Raptor", price=64_000)
    ]
    rows = tables(ads, [*us_cars(10, "F-150", "XLT"), *raptors])["versus_us"]
    found = {row["slug"]: (row["gap"], row["versions"]) for row in rows}
    assert found == {"ford-f-150": (10, ["XLT"]), "ford-raptor": (25, ["RAPTOR"])}


def changed(table: str, **values: object) -> Numbers:
    numbers = public_numbers(cars(9), us_cars(), US_ON)
    first, *others = numbers.tables[table]
    return replace(numbers, tables=numbers.tables | {table: [first | values, *others]})


@pytest.mark.parametrize(
    ("table", "values", "why"),
    [
        ("models", {"phone": "x"}, "not the approved fields of models"),
        ("models", {"model": "Corolla 787-555-0101"}, "has a text that isn't a name"),
        ("models", {"model": "Llama al\nJosé"}, "has a text that isn't a name"),
        ("models", {"model": "dealer@example.com"}, "has a text that isn't a name"),
        ("towns", {"ads": 1.5}, "is not a number or a name"),
        ("region_results", {"counts_as": "más 787-555-0101"}, "has a text that isn't a name"),
        ("model_prices", {"miles": 10_000}, "its ads don't reach them"),
        ("model_prices", {"miles": 150_000}, "its ads don't reach them"),
    ],
)
def test_nothing_outside_of_the_list_passes_the_last_look(
    table: str, values: Row, why: str
) -> None:
    with pytest.raises(PublicDataError, match=why):
        check(changed(table, **values))


@pytest.mark.parametrize("margin", [(-1.0, 2.0, 1.0), (2.0, 1.0, 3.0), (-50.0, 2.0, 1000.0)])
def test_a_margin_the_website_would_refuse_does_not_pass(margin: tuple[float, ...]) -> None:
    """A saved day goes with every upload, so a bad one would stop them all."""
    ends = dict(zip(("margin_low", "difference", "margin_high"), margin, strict=True))
    with pytest.raises(PublicDataError, match="a margin that can't be right"):
        check(changed("region_results", **ends))


def test_a_table_outside_of_the_list_does_not_pass() -> None:
    numbers = public_numbers(cars(9), us_cars(), US_ON)
    with pytest.raises(PublicDataError, match="not the approved tables"):
        check(replace(numbers, tables=numbers.tables | {"deals": []}))


@pytest.mark.parametrize("table", ["models", "versus_us"])
def test_two_equal_addresses_do_not_pass(table: str) -> None:
    numbers = public_numbers(cars(9), us_cars(), US_ON)
    twice = numbers.tables[table] * 2
    with pytest.raises(PublicDataError, match=f"{table} has the address toyota-corolla twice"):
        check(replace(numbers, tables=numbers.tables | {table: twice}))


def test_ads_come_with_their_town(tmp_path: Path) -> None:
    (ad,) = clean_ads(database(tmp_path, {"town": "Ponce"}))
    assert ad.town == "Ponce"


def test_no_ads_is_an_error() -> None:
    with pytest.raises(PublicDataError, match="no used ads"):
        public_numbers([], us_cars(), US_ON)
