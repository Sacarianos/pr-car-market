"""Which saved ads the analysis counts. Every ad here is made up."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from car_market.clean import Reason, clean_ads
from car_market.cli import main
from car_market.store import SCHEMA, StoreError

CAR = {
    "title": "Toyota Corolla 2018",
    "make_id": 1,
    "make": "Toyota",
    "model_id": 10,
    "model": "Corolla",
    "year": 2018,
    "price": 12_000,
    "mileage": 81_000,
    "condition": "Usado",
    "vehicle_type_id": 1,
    "dealer_id": 0,
    "phones": '["7875550101"]',
    "photo_urls": "[]",
    "warnings": "[]",
    "first_seen": "2026-12-07T12:00:00Z",
    "last_seen": "2026-12-07T12:00:00Z",
}


def database(folder: Path, *ads: dict[str, Any]) -> Path:
    """One ad per dict, numbered from 1. Each starts as CAR, with its own mileage and phone."""
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "market.db"
    with closing(sqlite3.connect(db)) as connection, connection:
        for table in SCHEMA:
            connection.execute(table)
        for ad_id, changes in enumerate(ads, start=1):
            own = {"mileage": 81_000 + ad_id, "phones": json.dumps([f"787555{ad_id:04}"])}
            ad = CAR | {"ad_id": ad_id} | own | changes
            marks = ", ".join("?" * len(ad))
            connection.execute(
                f"INSERT INTO ads ({', '.join(ad)}) VALUES ({marks})", tuple(ad.values())
            )
    return db


def reasons(folder: Path, *ads: dict[str, Any]) -> list[set[Reason]]:
    return [set(ad.reasons) for ad in clean_ads(database(folder, *ads))]


def test_an_ordinary_ad_counts_everywhere(tmp_path: Path) -> None:
    (ad,) = clean_ads(database(tmp_path, {}))
    assert (ad.reasons, ad.counts, ad.price_counts, ad.mileage_counts) == ((), True, True, True)
    assert (ad.ad_id, ad.make, ad.model, ad.year, ad.price) == (1, "Toyota", "Corolla", 2018, 12000)


@pytest.mark.parametrize("type_id", [1, 5, 12, 13, 15, 26])
def test_cars_are_kept(tmp_path: Path, type_id: int) -> None:
    assert reasons(tmp_path, {"vehicle_type_id": type_id}) == [set()]


@pytest.mark.parametrize("type_id", [2, 6, 16, 17, 19, 22])
def test_other_vehicles_are_left_out(tmp_path: Path, type_id: int) -> None:
    (ad,) = clean_ads(database(tmp_path, {"vehicle_type_id": type_id}))
    assert (ad.reasons, ad.counts, ad.price_counts, ad.mileage_counts) == (
        (Reason.NOT_A_CAR,),
        False,
        False,
        False,
    )


@pytest.mark.parametrize("type_id", [None, 99])
def test_a_type_we_have_not_seen_is_left_out_under_its_own_name(
    tmp_path: Path, type_id: int | None
) -> None:
    (ad,) = clean_ads(database(tmp_path, {"vehicle_type_id": type_id}))
    assert (ad.reasons, ad.counts) == ((Reason.UNKNOWN_TYPE,), False)


@pytest.mark.parametrize(
    ("price", "expected"),
    [
        (None, {Reason.NO_PRICE}),
        (0, {Reason.PRICE}),
        (499, {Reason.PRICE}),
        (500, set[Reason]()),
        (1_000_000, set[Reason]()),
        (1_000_001, {Reason.PRICE}),
    ],
)
def test_price_limits(tmp_path: Path, price: int | None, expected: set[Reason]) -> None:
    (ad,) = clean_ads(database(tmp_path, {"price": price}))
    assert set(ad.reasons) == expected
    assert (ad.counts, ad.price_counts, ad.mileage_counts) == (True, not expected, True)


@pytest.mark.parametrize(
    ("price", "odd"), [(3_999, True), (4_000, False), (48_000, False), (48_001, True)]
)
def test_a_price_far_from_similar_cars_is_flagged(tmp_path: Path, price: int, odd: bool) -> None:
    ads = [{"price": price}, *[{"year": year} for year in (2016, 2017, 2018, 2019, 2020)]]
    assert reasons(tmp_path, *ads) == [{Reason.PRICE} if odd else set(), *[set[Reason]()] * 5]


@pytest.mark.parametrize(
    "fifth",
    [
        {"year": 2015},
        {"model_id": 11},
        {"make_id": 2},
        {"price": None},
        {"price": 400},
        {"vehicle_type_id": 16},
    ],
)
def test_fewer_than_five_similar_cars_is_no_comparison(
    tmp_path: Path, fifth: dict[str, Any]
) -> None:
    ads = [{"price": 2_000}, {}, {}, {}, {}, fifth]
    assert reasons(tmp_path, *ads)[0] == set()


def test_a_repeat_is_not_a_similar_car(tmp_path: Path) -> None:
    repeat = {"mileage": 50_000, "phones": '["7875559999"]'}
    assert reasons(tmp_path, {"price": 2_000}, {}, {}, {}, repeat, repeat)[0] == set()


@pytest.mark.parametrize(
    ("mileage", "year", "expected"),
    [
        (None, 2018, {Reason.NO_MILEAGE}),
        (0, 2018, {Reason.NO_MILEAGE}),
        (0, 2026, {Reason.NO_MILEAGE}),
        (78, 2019, {Reason.LOW_MILEAGE}),
        (999, 2024, {Reason.LOW_MILEAGE}),
        (1_000, 2024, set[Reason]()),
        (432, 2025, set[Reason]()),
        (80_000, 2025, set[Reason]()),
        (80_001, 2025, {Reason.HIGH_MILEAGE}),
        (40_001, 2027, {Reason.HIGH_MILEAGE}),
        (500_000, 1995, set[Reason]()),
        (500_001, 1995, {Reason.HIGH_MILEAGE}),
    ],
)
def test_mileage_of_a_used_car(
    tmp_path: Path, mileage: int | None, year: int, expected: set[Reason]
) -> None:
    (ad,) = clean_ads(database(tmp_path, {"mileage": mileage, "year": year}))
    assert set(ad.reasons) == expected
    assert (ad.counts, ad.price_counts, ad.mileage_counts) == (True, True, not expected)


@pytest.mark.parametrize("mileage", [None, 0, 5])
def test_a_new_car_needs_no_mileage(tmp_path: Path, mileage: int | None) -> None:
    (ad,) = clean_ads(database(tmp_path, {"condition": "Nuevo", "mileage": mileage, "year": 2024}))
    assert (ad.reasons, ad.price_counts, ad.mileage_counts) == ((), True, mileage is not None)


SAME = {"mileage": 50_000, "phones": '["7875559999"]'}


def test_a_repeat_ad_counts_once_and_the_newest_stays(tmp_path: Path) -> None:
    first, second, third = clean_ads(database(tmp_path, SAME, SAME | {"price": 11_000}, {}))
    assert first.reasons == (Reason.REPEAT,)
    assert (first.counts, first.price_counts, first.mileage_counts) == (False, False, False)
    assert (second.reasons, third.reasons) == ((), ())


def test_repeats_can_be_linked_through_a_third_ad(tmp_path: Path) -> None:
    phones = ['["7875550001"]', '["7875550001", "7875550002"]', '["7875550002"]']
    found = reasons(tmp_path, *[SAME | {"phones": phone} for phone in phones])
    assert found == [{Reason.REPEAT}, {Reason.REPEAT}, set()]


@pytest.mark.parametrize(
    "other",
    [
        {"phones": '["7875558888"]'},
        {"mileage": 50_001},
        {"year": 2019},
        {"model_id": 11},
        {"make_id": 2},
    ],
)
def test_a_different_car_or_seller_is_not_a_repeat(tmp_path: Path, other: dict[str, Any]) -> None:
    assert reasons(tmp_path, SAME, SAME | other) == [set(), set()]


@pytest.mark.parametrize(
    ("dealers", "repeat"), [((7, 7), True), ((7, 8), False), ((0, 0), False), ((7, 0), False)]
)
def test_the_same_dealer_is_the_same_seller(
    tmp_path: Path, dealers: tuple[int, int], repeat: bool
) -> None:
    """Dealer 0 is every private seller, so it matches nobody."""
    ads = [SAME | {"phones": "[]", "dealer_id": dealer} for dealer in dealers]
    assert reasons(tmp_path, *ads) == [{Reason.REPEAT} if repeat else set(), set()]


@pytest.mark.parametrize("phones", ["[]", '[""]'])
def test_ads_without_a_phone_do_not_match_each_other(tmp_path: Path, phones: str) -> None:
    ad = SAME | {"phones": phones}
    assert reasons(tmp_path, ad, ad) == [set(), set()]


@pytest.mark.parametrize(
    ("text", "repeat"),
    [
        *(("Stock: T1234567. Llame", True), ("stock # t1234567", True), ("Stock T1234567", True)),
        *(("Stock #: T1234567", True), ("Stock No. T1234567", True), ("Stock: T7654321", False)),
        *(("Stock No: T1234567", True), ("Stock No T1234567", True)),
        *(("Stock Number: T1234567", True), ("Stock: T1234567-2", False)),
        *(("in stock now", False), ("en stock, T1234567", False)),
    ],
)
def test_the_same_stock_number_is_a_repeat(tmp_path: Path, text: str, repeat: bool) -> None:
    ad = SAME | {"phones": "[]"}
    found = reasons(tmp_path, ad | {"description": text}, ad | {"description": "STOCK#T1234567"})
    assert found == [{Reason.REPEAT} if repeat else set(), set()]


@pytest.mark.parametrize(
    ("first", "second", "repeat"),
    [
        ("Stock: T-1234567", "stock # t-1234567.", True),
        ("Stock: 24-1234", "Stock: 24-1234", True),
        ("Stock: 24-1234", "Stock: 24-5678", False),
        ("Stock: 2018-1234", "Stock: 2018-1234", True),
        *((text, text, False) for text in ("en stock 2018 Toyota", "In stock 4x4", "Stock: 2018")),
        *((text, text, False) for text in ("in stock 787-555-1234", "Stock: 787-555-1234")),
        *((text, text, False) for text in ("Stock 787 555 1234", "Stock 7875551234")),
        *((text, text, False) for text in ("Stock 787.555.1234", "Stock 50,000 millas")),
        *((text, text, False) for text in ("Stock: 787 555 1234", "Stock: 50,000 millas")),
        *((text, text, False) for text in ("Todo stock 50000 millas", "motor stock 4 cilindros")),
        *((text, text, False) for text in ("Stock 4 puertas", "Stock 4x4", "stock 100% original")),
        *((text, text, False) for text in ("motor stock V6", "Stock F150", "Stock RAM1500")),
        *((text, text, True) for text in ("Stock #50123", "Stock No. 50123", "Stock Number 50123")),
    ],
)
def test_only_a_whole_stock_number_links_two_ads(
    tmp_path: Path, first: str, second: str, repeat: bool
) -> None:
    ads = [SAME | {"phones": "[]", "description": text} for text in (first, second)]
    assert reasons(tmp_path, *ads) == [{Reason.REPEAT} if repeat else set(), set()]


def test_a_car_with_no_condition_is_not_called_used(tmp_path: Path) -> None:
    ads = [{"condition": None, "mileage": mileage} for mileage in (None, 0, 78, 81_000)]
    found = reasons(tmp_path, *ads)
    assert found == [{Reason.NO_MILEAGE}, {Reason.NO_MILEAGE}, {Reason.LOW_MILEAGE}, set()]
    assert all("used" not in reason for reason in Reason)


@pytest.mark.parametrize("mileage", [None, 0, 10, 999])
def test_new_cars_without_real_mileage_are_not_repeats(tmp_path: Path, mileage: int | None) -> None:
    ad = SAME | {"condition": "Nuevo", "mileage": mileage, "year": 2027}
    assert reasons(tmp_path, ad, ad) == [set(), set()]


def test_cleaning_changes_nothing_in_the_database(tmp_path: Path) -> None:
    db = database(tmp_path, SAME, SAME, {"price": 1, "mileage": 0})
    before = db.read_bytes()
    clean_ads(db)
    assert db.read_bytes() == before


def test_a_missing_database_is_an_error_and_is_not_created(tmp_path: Path) -> None:
    with pytest.raises(sqlite3.Error):
        clean_ads(tmp_path / "market.db")
    assert not (tmp_path / "market.db").exists()


def test_a_database_from_another_version_is_an_error(tmp_path: Path) -> None:
    db = database(tmp_path, {})
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("ALTER TABLE ads ADD COLUMN extra TEXT")
    with pytest.raises(StoreError, match="delete it and load again"):
        clean_ads(db)


def test_the_report_counts_each_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    trailer = {"vehicle_type_id": 22, "price": 1, "mileage": 0}
    database(tmp_path / "data", SAME, SAME, {"price": 1, "mileage": 0}, {"price": None}, trailer)
    monkeypatch.chdir(tmp_path)
    assert main(["report"]) == 0
    assert capsys.readouterr().out == (
        "5 ads saved, 3 counted\n"
        "\n"
        "Not counted at all\n"
        "      1  not a car\n"
        "      0  vehicle type not known\n"
        "      1  repeat of another ad\n"
        "\n"
        "Counted, but left out of prices\n"
        "      1  no price\n"
        "      1  price looks wrong\n"
        "      1  ads left with a price\n"
        "\n"
        "Counted, but left out of mileage\n"
        "      1  no mileage, and not marked new\n"
        "      0  mileage too low for its age\n"
        "      0  mileage too high for its age\n"
        "      0  new with no mileage\n"
        "      2  ads left with mileage\n"
        "\n"
        "Since we first saw each ad, of every kind\n"
        "      0  changed price\n"
        "      0  ask less now\n"
        "      0  ask more now\n"
        "      0  gone, sold or not\n"
    )


def test_the_report_without_a_database_says_what_to_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["report"]) == 1
    assert "no database at data/market.db: run car-market load first" in capsys.readouterr().err
    assert not (tmp_path / "data").exists()
