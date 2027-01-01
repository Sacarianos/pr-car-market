"""The upload, into a real Postgres with the website's own tables, on this computer only."""

import json
import os
import subprocess
from collections.abc import Generator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from test_clean import database
from test_public import US_ON, cars, us_cars
from us_fakes import listing

from car_market import cli, upload
from car_market.public import COLUMNS, Numbers, public_numbers
from car_market.towns import REGIONS
from car_market.upload import UploadError, read_address, run

WEBSITE = sorted((Path(__file__).parent / "website").glob("*.sql"))


def programs() -> Path:
    """Ubuntu keeps Postgres out of the PATH. GitHub's machine has it too."""
    found = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    assert found, "these tests need Postgres: sudo apt install postgresql"
    return found[-1].parent


@pytest.fixture(scope="session")
def server(tmp_path_factory: pytest.TempPathFactory) -> Generator[str]:
    """The address of an empty server that only this computer can reach, through a file."""
    folder = tmp_path_factory.mktemp("postgres")
    socket = tmp_path_factory.mktemp("s")
    control = [str(programs() / "pg_ctl"), "-D", str(folder / "data"), "-w"]
    subprocess.run(
        [programs() / "initdb", "-D", folder / "data", "-U", "owner", "-A", "trust", "-N"],
        check=True,
        capture_output=True,
    )
    options = f"-c listen_addresses='' -c unix_socket_directories='{socket}' -c fsync=off"
    subprocess.run(
        [*control, "-l", str(folder / "log"), "-o", options, "start"], check=True, timeout=60
    )
    try:
        yield f"postgresql://owner:x@/postgres?host={socket}&sslmode=disable"
    finally:
        subprocess.run([*control, "-m", "immediate", "stop"], check=True, capture_output=True)


@pytest.fixture
def owner(server: str) -> Generator[str]:
    """The website's database, empty, signed in as its owner."""
    roles = "drop role if exists website; drop role if exists uploader;"
    run(server, "create database cars")
    address = server.replace("/postgres?", "/cars?")
    run(address, "\n".join(file.read_text() for file in WEBSITE))
    run(address, "alter role uploader login; alter role website login")
    yield address
    run(server, "drop database cars")
    run(server, roles)


@pytest.fixture
def uploader(owner: str) -> str:
    return owner.replace("//owner:", "//uploader:")


def made_up(count: int = 9, **ad: Any) -> Numbers:
    return public_numbers(cars(count, **ad), us_cars(), US_ON)


def online(owner: str) -> dict[str, list[dict[str, Any]]]:
    """Every row of every table, as the website sees it."""
    found: dict[str, list[dict[str, Any]]] = {}
    for table, columns in COLUMNS.items():
        rows = run(
            owner.replace("//owner:", "//website:"),
            f"select coalesce(json_agg(r), '[]') from (select {', '.join(columns)} from {table}) r",
        )
        found[table] = json.loads(rows)
    return found


def in_order(tables: dict[str, list[dict[str, Any]]]) -> dict[str, list[str]]:
    return {name: sorted(map(json.dumps, rows)) for name, rows in tables.items()}


def test_the_website_gets_the_numbers_as_they_are(owner: str, uploader: str) -> None:
    numbers = made_up()
    assert all(numbers.tables.values())
    upload.upload(numbers, uploader)
    assert in_order(online(owner)) == in_order(numbers.tables)


def test_a_second_upload_replaces_the_first(owner: str, uploader: str) -> None:
    yaris = (49, 5, "Toyota", "Yaris")
    both = [*cars(9), *cars(2, start=50, car=yaris)]
    upload.upload(public_numbers(both, us_cars(), US_ON), uploader)
    newer = public_numbers(cars(12, price=22_000), us_cars(), date(2027, 1, 1))
    upload.upload(newer, uploader)
    assert in_order(online(owner)) == in_order(newer.tables)


def test_an_upload_keeps_what_other_uploads_saved(owner: str, uploader: str) -> None:
    upload.upload(made_up(), uploader)
    run(
        uploader,
        "insert into month_results (slug, month, ads) values ('toyota-corolla', '2026-12-1', 9)",
    )
    upload.upload(made_up(10), uploader)
    assert run(owner, "select count(*) from month_results") == "1"


def test_a_day_of_the_regions_that_is_online_never_changes(owner: str, uploader: str) -> None:
    sur = "select ads_on, ads from region_results where region = 'Sur' order by ads_on"

    def upload_a_day(day: str, ads: int) -> None:
        numbers = made_up()
        row = {"region": "Sur", "ads_on": day, "ads": ads}
        rows = [dict.fromkeys(COLUMNS["region_results"]) | row]
        upload.upload(replace(numbers, tables=numbers.tables | {"region_results": rows}), uploader)

    upload_a_day("2026-12-28", 5)
    upload_a_day("2026-12-28", 6)
    upload_a_day("2027-01-01", 7)
    assert run(owner, sur).splitlines() == ["2026-12-28|5", "2027-01-01|7"]


def test_a_failed_upload_leaves_the_old_numbers(owner: str, uploader: str) -> None:
    old = made_up()
    upload.upload(old, uploader)
    new = made_up(10)
    # The last table to go in, so all the others are already changed when it fails.
    prices = [row | {"low": row["high"] + 1} for row in new.tables["model_prices"]]
    with pytest.raises(UploadError, match="violates check constraint"):
        upload.upload(replace(new, tables=new.tables | {"model_prices": prices}), uploader)
    assert in_order(online(owner)) == in_order(old.tables)


@pytest.mark.parametrize(
    "change",
    [
        "alter table models add column color text",
        "alter table versus_us rename column gap to difference",
        "drop table model_prices",
    ],
)
def test_a_changed_website_stops_the_upload(owner: str, uploader: str, change: str) -> None:
    run(owner, change)
    with pytest.raises(UploadError, match="table changed"):
        upload.upload(made_up(), uploader)
    assert run(owner, "select count(*) from market") == "0"


def test_the_upload_and_the_website_agree_on_the_tables(uploader: str) -> None:
    """`make website` checks that this copy of the tables is the website's."""
    found = json.loads(run(uploader, upload.FORMAT))
    # The website has these too, for numbers that other issues bring.
    later = {"month_results", "safety", "deals"}
    assert {name: set(columns) for name, columns in found.items() if name not in later} == {
        name: set(columns) for name, columns in COLUMNS.items()
    }


def test_older_numbers_never_replace_newer_ones(uploader: str) -> None:
    upload.upload(made_up(), uploader)
    older = [replace(ad, last_seen="2026-12-20T12:00:00Z") for ad in cars(9)]
    with pytest.raises(UploadError, match="newer numbers, from 2026-12-28"):
        upload.upload(public_numbers(older, us_cars(), US_ON), uploader)


def test_a_message_cut_in_the_middle_changes_nothing(
    owner: str, uploader: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = made_up()
    upload.upload(old, uploader)
    real = upload.run

    def cut(address: str, sql: str) -> str:
        before, _, _ = sql.partition("insert into model_prices")
        return real(address, before)

    monkeypatch.setattr(upload, "run", cut)
    upload.upload(made_up(10), uploader)
    monkeypatch.undo()
    assert in_order(online(owner)) == in_order(old.tables)


def test_far_fewer_ads_are_a_mistake(uploader: str) -> None:
    upload.upload(made_up(20), uploader)
    with pytest.raises(UploadError, match="only 9 ads, and the website has 20"):
        upload.upload(made_up(9), uploader)


def test_unapproved_numbers_never_reach_psql(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("psql was started")

    monkeypatch.setattr(subprocess, "run", never)
    numbers = made_up()
    models = [row | {"model": "787-555-0101"} for row in numbers.tables["models"]]
    with pytest.raises(UploadError, match="isn't a name"):
        upload.upload(replace(numbers, tables=numbers.tables | {"models": models}), "x")


def test_the_password_is_only_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake(command: list[str], **more: Any) -> subprocess.CompletedProcess[str]:
        seen.update(command=command, env=more["env"])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake)
    run("postgresql://uploader:s%40cret@db.example/cars?sslmode=require", "select 1")
    assert "s@cret" not in " ".join(seen["command"])
    assert (seen["env"]["PGPASSWORD"], seen["env"]["PGSSLMODE"]) == ("s@cret", "require")
    assert os.environ.get("PGPASSWORD") is None


def test_problems_say_what_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UploadError, match="can't read"):
        read_address(tmp_path / "nothing.url")
    for wrong in (
        "not an address",
        "postgresql://u:s3cret@ss/w@h/db",
        "postgresql://u:p@s3cret.invalid?x@h/db",
        "postgresql://u:p@s3cret.invalid#x@h/db",
        "postgresql://u:s℀cret@h/db",
    ):
        with pytest.raises(UploadError, match="doesn't look like one") as error:
            run(wrong, "select 1")
        assert "s3cret" not in str(error.value) and "℀" not in str(error.value)

    def slow(*_: object, **__: object) -> None:
        raise subprocess.TimeoutExpired("psql", 300)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(UploadError, match="no answer in 300 seconds"):
        run("postgresql://u:p@db.example/cars", "select 1")
    monkeypatch.undo()
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(UploadError, match="psql is missing"):
        run("postgresql://u:p@db.example/cars", "select 1")


# What an ad says about a person, in every field that has a text. None of it may leave.
PRIVATE = {
    "title": "Corolla LE SECRETO llama a Rosita",
    "seller_name": "Rosita Privada Auto",
    "phones": '["7875550199"]',
    "description": "Pregunta por Rosita al 787-555-0188, rosita@example.com. Corolla LE",
    "price_note": "Rosita acepta trade-in",
    "photo_urls": '["https://example.com/foto-secreta.jpg"]',
    "photo_date": "2025-03-04",
    "warnings": '["aviso secreto"]',
    "dealer_id": 7654321,
    "inbox_id": 8765432,
    "transmission": "Secreta",
    "fuel": "Secreto",
}
MARKS = (
    *(
        "secret",
        "rosita",
        "privada",
        "787",
        "555",
        "0199",
        "0188",
        "@",
        "http",
        "foto",
        "2025-03-04",
    ),
    *("7654321", "8765432", "9100"),
)


@pytest.fixture
def laptop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, uploader: str) -> Path:
    """A laptop with private ads, US ads, and the address of the online database."""
    ads = [
        PRIVATE
        | {
            "ad_id": 91000000 + n,
            "make_id": 49,
            "model_id": 717,
            "year": 2023,
            "price": 24_000,
            "mileage": 30_000 + 5_000 * n,
            "town": town,
        }
        for n, town in enumerate(["Ponce", "Calle Rosita 787", *["Caguas"] * 8])
    ]
    database(tmp_path / "data", *ads)
    month = tmp_path / "data/us/2026-12"
    month.mkdir(parents=True)
    listings = [listing(vin=f"VIN787{i}", miles=29_000 + 9_000 * i) for i in range(10)]
    (month / "answers.json").write_text(json.dumps({"data": listings}))
    (month / "finished").write_text("2026-12-05\n")
    (tmp_path / "address").write_text(uploader)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "ADDRESS_FILE", tmp_path / "address")
    return tmp_path


def test_nothing_private_is_uploaded(
    laptop: Path, owner: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []
    real = upload.run

    def spy(address: str, sql: str) -> str:
        sent.append(sql)
        return real(address, sql)

    monkeypatch.setattr(upload, "run", spy)
    assert cli.main(["upload", "--live"]) == 0
    files = "".join(file.read_text() for file in Path("data/upload").iterdir())
    everything = ("\n".join(sent) + files + json.dumps(online(owner))).lower()
    assert "toyota" in everything and "ponce" in everything
    assert [mark for mark in MARKS if mark in everything] == []
    assert online(owner)["market"][0]["us_on"] == "2026-12-05"
    assert cli.LAST_UPLOAD.exists()  # From now on, each update uploads too.


def test_without_live_it_only_saves_what_it_would_send(
    laptop: Path, owner: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["upload"]) == 1
    assert "add --live" in capsys.readouterr().err
    assert run(owner, "select count(*) from market") == "0"
    assert {file.stem for file in Path("data/upload").iterdir()} == set(COLUMNS)
    assert "toyota-corolla,Toyota,Corolla,car,10" in Path("data/upload/models.csv").read_text()
    assert not cli.LAST_UPLOAD.exists()


def test_us_prices_without_their_date_are_an_error(
    laptop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Path("data/us/2026-12/finished").write_text("")
    assert cli.main(["upload", "--live"]) == 1
    assert "has no date in it" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["data/market.db", "data/us/2026-12/finished", "address"])
def test_an_upload_that_cannot_start_says_why(
    laptop: Path, missing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    Path(missing).unlink()
    assert cli.main(["upload", "--live"]) == 1
    assert "nothing uploaded: no " in capsys.readouterr().err
    assert not cli.LAST_UPLOAD.exists()


def test_each_day_of_the_regions_is_saved_once_and_all_of_them_are_sent(
    laptop: Path, owner: str
) -> None:
    """A day that failed to upload goes with the next one."""
    assert cli.main(["upload", "--live"]) == 0
    (today,) = Path("data/regions").iterdir()
    rows = json.loads(today.read_text())
    assert [row["region"] for row in rows] == list(REGIONS)
    # Of 10: one has no town, and no other ad reaches the miles of the first and the last.
    assert sum(row["ads"] for row in rows) == 7

    earlier = [row | {"ads_on": "2026-01-05", "ads": 1} for row in rows]
    (today.parent / "2026-01-05.json").write_text(json.dumps(earlier))
    today.write_text(json.dumps([row | {"ads": 2} for row in rows]))
    assert cli.main(["upload", "--live"]) == 0
    assert {row["ads"] for row in json.loads(today.read_text())} == {2}  # Not worked out again.
    online_days = run(owner, "select ads_on, sum(ads) from region_results group by 1 order by 1")
    assert online_days.splitlines() == ["2026-01-05|6", f"{today.stem}|7"]


def test_without_live_no_day_of_the_regions_is_saved(laptop: Path) -> None:
    assert cli.main(["upload"]) == 1
    assert not Path("data/regions").exists()


def test_a_refused_upload_does_not_decide_the_day_of_the_regions(laptop: Path, owner: str) -> None:
    """The website refuses far fewer ads. Saved, that day would go online with the next upload."""
    run(owner, "insert into market (ads, ads_on) values (1000, '2026-01-01')")
    assert cli.main(["upload", "--live"]) == 1
    assert not Path("data/regions").exists()


def test_a_day_that_could_not_be_sent_stays_for_the_next_upload(
    laptop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_internet(address: str, sql: str) -> str:
        if sql.startswith("begin"):
            raise UploadError("connection lost")
        return real(address, sql)

    real = upload.run
    monkeypatch.setattr(upload, "run", no_internet)
    assert cli.main(["upload", "--live"]) == 1
    assert len(list(Path("data/regions").iterdir())) == 1
