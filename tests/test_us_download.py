import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from us_fakes import listing, local

from car_market.us_download import Answer, Query, UsDownloadError, download, plan


def ads(count: int = 10, **ad: Any):
    return [local(ad_id=i, mileage=30_000 + i, **ad) for i in range(count)]


class FakeApi:
    def __init__(self, *statuses: int, remaining: str | None = "900", data: int = 1) -> None:
        self.statuses, self.remaining, self.data = list(statuses), remaining, data
        self.urls: list[str] = []
        self.headers: list[dict[str, str]] = []

    def __call__(self, url: str, headers: dict[str, str]) -> Answer:
        self.urls.append(url)
        self.headers.append(headers)
        status = self.statuses.pop(0) if self.statuses else 200
        body = {"total": self.data, "data": [listing()] * self.data}
        usage = {} if self.remaining is None else {"x-usage-remaining": self.remaining}
        return Answer(status, usage, json.dumps(body).encode())


def run(folder: Path, api: FakeApi, queries: list[Query], **options: Any):
    return download(
        queries, folder, api, key="secret-key", sleep=lambda _: None, log=lambda _: None, **options
    )


def params(url: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}


def test_the_plan_asks_for_each_version_and_the_years_around_it() -> None:
    queries = plan(ads(40, year=2023))

    assert [(q.make, q.model, q.trims, q.years, q.page) for q in queries] == [
        ("Toyota", "Corolla", "LE", "2022-2024", 1),
        ("Toyota", "Corolla", "LE", "2022-2024", 2),
    ]


def test_the_plan_splits_years_that_are_far_apart() -> None:
    old, recent = (
        ads(20, year=2019),
        [local(ad_id=50 + i, year=2025, mileage=50_000 + i) for i in range(20)],
    )

    queries = plan(old + recent)

    assert [q.years for q in queries] == ["2018-2020", "2024-2026"]


def test_the_plan_asks_nothing_for_a_model_with_too_few_ads() -> None:
    assert plan(ads(7)) == []


def test_the_key_goes_in_a_header_and_never_in_the_address(tmp_path: Path) -> None:
    api = FakeApi()

    run(tmp_path, api, plan(ads(40)))

    assert api.headers[0]["Authorization"] == "Bearer secret-key"
    assert "secret-key" not in api.urls[0]
    assert params(api.urls[0]) == {
        "vehicle.make": "Toyota",
        "vehicle.model": "Corolla",
        "vehicle.trim": "LE",
        "vehicle.year": "2022-2024",
        "retailListing.used": "true",
        "limit": "20",
        "page": "1",
        "includes": "total",
    }


def test_a_saved_answer_is_not_paid_for_twice(tmp_path: Path) -> None:
    first, second = FakeApi(), FakeApi()
    run(tmp_path, first, plan(ads(40)))

    result = run(tmp_path, second, plan(ads(40)))

    assert second.urls == []
    assert (result.asked, result.saved_before) == (0, 1)


def test_it_stops_when_few_calls_are_left(tmp_path: Path) -> None:
    queries = plan(
        ads(year=2019) + [local(ad_id=50 + i, year=2025, mileage=50_000 + i) for i in range(10)]
    )
    api = FakeApi(remaining="49")

    with pytest.raises(UsDownloadError, match="only 49 calls left"):
        run(tmp_path, api, queries)

    assert len(api.urls) == 1
    assert len(list(tmp_path.glob("*.json"))) == 1  # The answer we paid for is kept.


def test_an_answer_that_does_not_say_how_many_calls_are_left_stops_it(tmp_path: Path) -> None:
    with pytest.raises(UsDownloadError, match="x-usage-remaining"):
        run(tmp_path, FakeApi(remaining=None), plan(ads(40)))


def test_it_stops_at_the_most_calls_it_may_make(tmp_path: Path) -> None:
    queries = plan(
        ads(year=2019) + [local(ad_id=50 + i, year=2025, mileage=50_000 + i) for i in range(10)]
    )

    with pytest.raises(UsDownloadError, match="1 calls"):
        run(tmp_path, FakeApi(), queries, most_calls=1)


def test_a_busy_server_is_tried_again_three_times(tmp_path: Path) -> None:
    api = FakeApi(429, 503)
    run(tmp_path, api, plan(ads(40)))
    assert len(api.urls) == 3

    broken = FakeApi(500, 500, 500, 500)
    with pytest.raises(UsDownloadError, match="500"):
        run(tmp_path / "other", broken, plan(ads(40)))
    assert len(broken.urls) == 3


def test_a_refused_key_stops_at_once_without_showing_it(tmp_path: Path) -> None:
    api = FakeApi(401)

    with pytest.raises(UsDownloadError) as error:
        run(tmp_path, api, plan(ads(40)))

    assert len(api.urls) == 1
    assert "secret-key" not in str(error.value)
    assert list(tmp_path.glob("*.json")) == []


def test_an_empty_answer_is_an_error_even_when_it_was_saved(tmp_path: Path) -> None:
    class NoXse(FakeApi):
        def __call__(self, url: str, headers: dict[str, str]) -> Answer:
            self.data = 0 if params(url)["vehicle.trim"] == "XSE" else 1
            return super().__call__(url, headers)

    queries = plan([*ads(9), local(ad_id=50, title="Toyota Corolla XSE", mileage=40_000)])

    first = run(tmp_path, NoXse(), queries)
    second = run(tmp_path, NoXse(), queries)

    assert first.empty == second.empty == ["Toyota Corolla XSE"]


def test_a_finished_month_keeps_the_date_of_its_prices(tmp_path: Path) -> None:
    """Running it again asks for nothing or for little, so the prices are as old as before."""
    run(tmp_path, FakeApi(), plan(ads(40)))
    assert (tmp_path / "finished").read_text() == f"{date.today()}\n"
    (tmp_path / "finished").write_text("2026-12-05\n")

    again = FakeApi()
    run(tmp_path, again, plan(ads(40)))
    assert again.urls == []
    # Our own ads change, so it can ask for a few more. The rest are still from that day.
    run(tmp_path, again, plan([*ads(40), *ads(40, year=2017)]))
    assert again.urls != []

    assert (tmp_path / "finished").read_text() == "2026-12-05\n"


def test_a_finished_month_without_a_date_gets_the_one_of_its_answers(tmp_path: Path) -> None:
    run(tmp_path, FakeApi(), plan(ads(40)))
    (tmp_path / "finished").write_text("")
    for file in tmp_path.glob("*.json"):
        os.utime(file, (0, datetime(2026, 12, 7, 12).timestamp()))
    (tmp_path / "newer.json").touch()

    run(tmp_path, FakeApi(), plan(ads(40)))

    assert (tmp_path / "finished").read_text() == "2026-12-07\n"


def test_nothing_to_ask_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(UsDownloadError, match="nothing to ask"):
        run(tmp_path, FakeApi(), [])


def test_a_month_with_no_car_at_all_is_not_finished(tmp_path: Path) -> None:
    with pytest.raises(UsDownloadError, match="every answer was empty"):
        run(tmp_path, FakeApi(data=0), plan(ads()))

    assert not (tmp_path / "finished").exists()


def test_a_model_with_few_ads_asks_for_every_version_twice() -> None:
    one_odd = [*ads(9), local(ad_id=50, title="Toyota Corolla XSE", mileage=40_000)]

    queries = plan(one_odd)

    assert [(q.trims, q.page) for q in queries] == [("LE", 1), ("LE", 2), ("XSE", 1), ("XSE", 2)]


def test_one_empty_range_of_years_is_not_a_wrong_name(tmp_path: Path) -> None:
    class NoneInOldYears(FakeApi):
        def __call__(self, url: str, headers: dict[str, str]) -> Answer:
            self.data = 0 if params(url)["vehicle.year"].startswith("2018") else 1
            return super().__call__(url, headers)

    queries = plan(
        ads(20, year=2019) + [local(ad_id=50 + i, year=2025, mileage=50_000 + i) for i in range(20)]
    )

    assert run(tmp_path, NoneInOldYears(), queries).empty == []
