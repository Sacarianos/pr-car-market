import json
from pathlib import Path
from typing import Any

import pytest
from us_fakes import listing, local

from car_market.us_gap import FEWEST_LOCAL, UsDataError, compare, read_saved, table


def save(folder: Path, *listings: dict[str, Any], name: str = "one.json") -> Path:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(json.dumps({"total": len(listings), "data": list(listings)}))
    return folder


def us_corollas(count: int = 8, **same: Any) -> list[dict[str, Any]]:
    """Cars around 30,000 miles that all ask the same, so no adjustment changes the price."""
    return [listing(vin=f"V{i}", miles=29_000 + 250 * i, **same) for i in range(count)]


def test_the_gap_is_the_middle_of_each_cars_own_gap(tmp_path: Path) -> None:
    ads = [local(ad_id=i, price=24_000 if i < 5 else 26_000, mileage=30_000 + i) for i in range(9)]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    row = report.rows[0]
    assert (row.make, row.model, row.local_ads, row.us_ads) == ("Toyota", "Corolla", 9, 8)
    assert row.versions == {"LE": 9}
    assert (row.local_middle, row.us_middle) == (24_000, 20_000)
    assert row.gap == pytest.approx(0.20)


def test_it_compares_only_the_same_version(tmp_path: Path) -> None:
    saved = us_corollas() + [listing(vin=f"X{i}", trim="XSE", price=40_000) for i in range(8)]
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]

    report = compare(ads, read_saved(save(tmp_path / "us", *saved)).ads)

    assert report.rows[0].us_middle == 20_000


def test_each_us_price_is_moved_to_the_local_cars_miles(tmp_path: Path) -> None:
    saved = [
        listing(vin=f"V{i}", miles=miles, price=round(20_000 * 0.99 ** (miles / 1_000)))
        for i, miles in enumerate(range(10_000, 90_000, 10_000))
    ]
    ads = [local(ad_id=i, mileage=20_000 + i, price=18_000) for i in range(FEWEST_LOCAL)]

    report = compare(ads, read_saved(save(tmp_path / "us", *saved)).ads)

    assert report.rows[0].us_middle == pytest.approx(20_000 * 0.99**20, rel=0.01)


def test_too_few_local_ads_get_a_reason_and_no_score(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL - 1)]
    ads.append(local(ad_id=99, title="Toyota Corolla", mileage=40_000))

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    assert not report.rows
    assert report.left_out[0].reason == "only 7 ads could be matched. It takes 8"


def test_too_few_us_ads_are_not_a_price(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas(7))).ads)

    assert not report.rows
    assert report.left_out[0].why == {"fewer than 8 US ads like it": 8}


def test_a_car_past_the_us_miles_is_left_out(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=90_000 + i) for i in range(FEWEST_LOCAL)]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    assert report.left_out[0].why == {"US ads don't reach its year or miles": 8}


def test_new_cars_other_reasons_and_old_cars_are_not_compared(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]
    ads += [local(ad_id=100, condition="Nuevo", price=1), local(ad_id=101, year=2009, price=1)]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    assert report.rows[0].local_ads == FEWEST_LOCAL


def test_hybrids_are_not_compared_with_gas_cars(tmp_path: Path) -> None:
    hybrid = "LE 4dr Sedan (1.8L 4cyl gas/electric hybrid CVT)"
    saved = us_corollas() + [
        listing(vin=f"H{i}", series=hybrid, price=30_000, miles=29_000 + 250 * i) for i in range(8)
    ]
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]

    report = compare(ads, read_saved(save(tmp_path / "us", *saved)).ads)

    assert report.rows[0].us_middle == 20_000


def test_the_same_car_saved_twice_counts_once(tmp_path: Path) -> None:
    folder = save(tmp_path / "us", *us_corollas())
    save(folder, *us_corollas(), name="two.json")

    assert len(read_saved(folder).ads) == 8


def test_listings_without_a_price_or_miles_are_skipped(tmp_path: Path) -> None:
    free = listing(vin="A", price=0)
    no_miles = listing(vin="B")
    del no_miles["retailListing"]["miles"]

    kept = listing(vin="C")

    saved = read_saved(save(tmp_path / "us", free, no_miles, kept))

    assert (len(saved.ads), saved.skipped) == (1, 2)


def test_a_saved_answer_without_listings_is_an_error(tmp_path: Path) -> None:
    folder = tmp_path / "us"
    folder.mkdir()
    (folder / "bad.json").write_text('{"error": "nope"}')

    with pytest.raises(UsDataError, match=r"bad\.json"):
        read_saved(folder)


def test_the_table_says_these_are_us_dealer_asking_prices(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]

    text = table(compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads))

    assert "US dealer asking prices" in text
    assert "Toyota Corolla" in text
    assert "+20%" in text


def test_ads_that_cannot_be_read_are_left_out_under_the_same_name(tmp_path: Path) -> None:
    ram = (89, 1860, "RAM", "1500")
    ads = [
        local(ad_id=i, car=ram, title="RAM 1500", mileage=30_000 + i) for i in range(FEWEST_LOCAL)
    ]

    report = compare(ads, [])

    assert [left.model for left in report.left_out] == ["Ram 1500"]


def test_when_the_drive_is_not_stated_it_shows_the_gap_both_ways(tmp_path: Path) -> None:
    two = us_corollas()
    four = [
        listing(vin=f"A{i}", drivetrain="AWD", price=25_000, miles=29_000 + 250 * i)
        for i in range(8)
    ]
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]

    row = compare(ads, read_saved(save(tmp_path / "us", *two, *four)).ads).rows[0]

    assert row.by_drive == pytest.approx((0.20, -0.04))
    assert "+20% to -4%" in table(compare(ads, read_saved(tmp_path / "us").ads))


def test_one_car_posted_twice_counts_once(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]
    ads += [local(ad_id=99, mileage=30_000, dealer_id=12)]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    assert report.rows[0].local_ads == FEWEST_LOCAL


def test_answers_with_no_usable_listing_are_an_error(tmp_path: Path) -> None:
    folder = save(tmp_path / "us", listing(price=0))

    with pytest.raises(UsDataError, match="no listing"):
        read_saved(folder)


def test_a_stated_drive_is_never_swapped_for_the_other(tmp_path: Path) -> None:
    ads = [
        local(ad_id=i, title="Toyota Corolla LE AWD", mileage=30_000 + i)
        for i in range(FEWEST_LOCAL)
    ]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    assert report.left_out[0].why == {"fewer than 8 US ads like it": 8}


def test_private_sellers_are_not_compared_with_us_dealers(tmp_path: Path) -> None:
    ads = [local(ad_id=i, mileage=30_000 + i) for i in range(FEWEST_LOCAL)]
    ads += [local(ad_id=50 + i, mileage=30_100 + i, price=15_000, dealer_id=0) for i in range(20)]

    report = compare(ads, read_saved(save(tmp_path / "us", *us_corollas())).ads)

    assert report.rows[0].local_ads == FEWEST_LOCAL
    assert report.rows[0].gap == pytest.approx(0.20)
    assert not compare(ads[1:], read_saved(tmp_path / "us").ads).rows
