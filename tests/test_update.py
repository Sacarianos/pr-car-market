"""The automatic update: a daily run, then a recheck. Nothing touches the site."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from car_market import cli, daily
from car_market.crawl import SECONDS_BETWEEN_REQUESTS, one_at_a_time
from car_market.daily import DailyResult
from car_market.recheck import RecheckResult
from car_market.upload import UploadError

LAST = Path("data/last_update.txt")
TRIED = Path("data/last_try.txt")


class Runs:
    def __init__(self) -> None:
        self.done: list[str] = []
        self.popups: list[tuple[str, str]] = []
        self.daily_problem: str | None = None
        self.recheck_problem: str | None = None
        self.recheck_finished = True
        self.load_fails = False


@pytest.fixture
def runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Runs:
    fake = Runs()

    def collect(*_: object, **__: object) -> DailyResult:
        fake.done.append("daily")
        return DailyResult(12, 2, 0, fake.daily_problem)

    def recheck(*_: object, **__: object) -> RecheckResult:
        fake.done.append("recheck")
        return RecheckResult(
            other_price=3,
            missing=4,
            older=5,
            problem=fake.recheck_problem,
            finished=fake.recheck_finished,
        )

    def load(_: Path) -> int:
        return int(fake.load_fails)

    def newest(_: Path) -> int:
        return 10_005_000

    def notify(run: str, text: str) -> None:
        fake.popups.append((run, text))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(daily, "collect", collect)
    monkeypatch.setattr(daily, "newest_ad", newest)
    monkeypatch.setattr(daily, "notify", notify)
    monkeypatch.setattr("time.sleep", lambda seconds: fake.done.append(f"wait {seconds}"))  # type: ignore[reportUnknownLambdaType]
    monkeypatch.setattr(cli, "recheck", recheck)
    monkeypatch.setattr(cli, "load_pages", load)
    Path("data").mkdir()
    Path("data/market.db").touch()
    return fake


def run(*options: str) -> int:
    return cli.main(["update", "--live", *options])


def today() -> str:
    return str(datetime.now(UTC).astimezone().date())


WHOLE = ["daily", f"wait {SECONDS_BETWEEN_REQUESTS}", "recheck"]


def test_does_nothing_without_live(runs: Runs) -> None:
    assert cli.main(["update"]) == 1
    assert runs.done == []


def test_runs_both_and_says_what_it_did(runs: Runs) -> None:
    assert run() == 0
    assert runs.done == WHOLE
    assert runs.popups == [("update", "done: 10 new ads, 12 older ones opened again or saved")]
    assert LAST.read_text() == f"{today()}\n"


@pytest.fixture
def uploads(runs: Runs, monkeypatch: pytest.MonkeyPatch) -> Runs:
    def upload(*_: object) -> None:
        runs.done.append("upload")

    monkeypatch.setattr(cli, "upload_numbers", upload)
    return runs


def test_an_update_uploads_nothing_until_the_first_upload_by_hand(uploads: Runs) -> None:
    assert run() == 0
    assert uploads.done == WHOLE


def test_after_that_each_update_uploads_its_numbers(uploads: Runs) -> None:
    cli.LAST_UPLOAD.touch()
    assert run() == 0
    assert uploads.done == [*WHOLE, "upload"]
    ((_, text),) = uploads.popups
    assert text.startswith("done: 10 new ads")
    assert text.endswith("The website has the new numbers")


def test_a_failed_upload_shows_a_popup_and_does_not_open_the_site_again(
    runs: Runs, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*_: object) -> None:
        raise UploadError("no answer in 300 seconds")

    monkeypatch.setattr(cli, "upload_numbers", fails)
    cli.LAST_UPLOAD.touch()
    assert run() == 1
    ((_, text),) = runs.popups
    assert text.endswith("The website keeps its old numbers: no answer in 300 seconds")
    assert LAST.exists()


def test_a_daily_run_with_a_problem_leaves_the_site_alone(runs: Runs) -> None:
    runs.daily_problem = "stopped early: 403 at ad 10005001"
    assert run() == 1
    assert runs.done == ["daily"]
    assert runs.popups == [("daily run", "stopped early: 403 at ad 10005001")]
    assert not LAST.exists()


def test_a_recheck_that_stopped_early_is_tried_again_the_next_day(runs: Runs) -> None:
    runs.recheck_problem = "stopped early: 403"
    runs.recheck_finished = False
    assert run() == 1
    assert runs.popups == [("recheck", "stopped early: 403")]
    assert not LAST.exists()


def test_a_recheck_that_ended_with_a_warning_is_not_repeated_every_night(runs: Runs) -> None:
    runs.recheck_problem = "2 results pages could not be read. See the terminal or data/update.log"
    assert run() == 1
    assert LAST.exists()


def test_ads_that_do_not_load_do_not_skip_the_recheck(runs: Runs) -> None:
    runs.load_fails = True
    assert run() == 1
    assert runs.done == WHOLE
    assert LAST.exists()


@pytest.mark.parametrize(
    ("now", "due"),
    [
        ("2026-12-30T23:00", False),
        ("2027-01-02T09:00", False),  # The day it is due, but before 7 PM.
        ("2027-01-02T19:00", True),
        ("2027-01-03T09:00", True),  # It was off at 7 PM, so it runs when it is back on.
        ("2027-01-09T12:00", True),
    ],
)
def test_it_is_due_at_7_pm_three_days_later_and_stays_due(runs: Runs, now: str, due: bool) -> None:
    LAST.write_text("2026-12-30\n")
    assert cli.is_due(datetime.fromisoformat(now), print) is due


@pytest.mark.parametrize(
    ("now", "due"),
    [("2027-01-03T09:30", False), ("2027-01-03T18:59", False), ("2027-01-03T19:00", True)],
)
def test_one_that_did_not_finish_waits_for_the_next_7_pm(runs: Runs, now: str, due: bool) -> None:
    LAST.write_text("2026-12-30\n")
    TRIED.write_text("2027-01-03T09:00:00\n")
    assert cli.is_due(datetime.fromisoformat(now), print) is due


@pytest.mark.parametrize("half", ["daily", "recheck"])
def test_a_blocked_update_does_not_go_back_when_it_is_started_again(runs: Runs, half: str) -> None:
    if half == "daily":
        runs.daily_problem = "stopped early: 403"
    else:
        runs.recheck_problem, runs.recheck_finished = "stopped early: 403", False
    assert run("--if-due") == 1
    asked = list(runs.done)
    assert run("--if-due") == 0
    assert runs.done == asked


def test_not_being_due_is_quiet_even_when_another_run_is_going(runs: Runs) -> None:
    LAST.write_text(today())
    with one_at_a_time(cli.LOCK):
        assert run("--if-due") == 0
    assert runs.popups == []


def test_a_crash_shows_a_popup(
    runs: Runs, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def full_disk(_: Path) -> int:
        raise OSError("no space left")

    monkeypatch.setattr(cli, "load_pages", full_disk)
    assert run() == 1
    assert runs.popups == [("update", "stopped: OSError: no space left")]
    assert "Traceback" in capsys.readouterr().err


def test_if_due_does_nothing_before_that(runs: Runs) -> None:
    LAST.write_text(today())
    assert run("--if-due") == 0
    assert runs.done == []
    assert runs.popups == []


def test_if_due_runs_after_that(runs: Runs) -> None:
    LAST.write_text(str(datetime.now(UTC).date() - timedelta(days=9)))
    assert run("--if-due") == 0
    assert runs.done == WHOLE


@pytest.mark.parametrize("missing", ["ads", "database"])
def test_an_update_that_cannot_start_shows_a_popup(
    runs: Runs, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    def no_ads(_: Path) -> None:
        return None

    if missing == "ads":
        monkeypatch.setattr(daily, "newest_ad", no_ads)
    else:
        Path("data/market.db").unlink()
    assert run() == 1
    assert runs.popups == [("update", "did not finish. See the terminal or data/update.log")]
    assert not LAST.exists()


def test_a_recheck_with_nothing_to_check_is_not_an_update(runs: Runs) -> None:
    runs.recheck_problem = "no loaded ads to recheck"
    runs.recheck_finished = False
    assert run() == 1
    assert not LAST.exists()


def test_if_due_runs_when_it_never_ran(runs: Runs) -> None:
    assert run("--if-due") == 0
    assert runs.done == WHOLE


def test_a_date_it_cannot_read_is_said_and_does_not_stop_updates(
    runs: Runs, capsys: pytest.CaptureFixture[str]
) -> None:
    LAST.write_text("soon")
    assert run("--if-due") == 0
    assert runs.done == WHOLE
    assert "data/last_update.txt has no date in it: 'soon'" in capsys.readouterr().err


@pytest.mark.parametrize(
    "command",
    [["update"], ["daily"], ["recheck"], ["scrape", "--start", "10005001"]],
    ids=lambda command: command[0],
)
def test_never_two_runs_at_once(
    runs: Runs, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    with one_at_a_time(cli.LOCK) as free:
        assert free
        assert cli.main([*command, "--live"]) == 1
    assert runs.done == []
    assert len(runs.popups) == (command == ["update"])
    assert "another run is going" in capsys.readouterr().err


def test_the_next_run_can_start_after_one_that_crashed(tmp_path: Path) -> None:
    lock = tmp_path / "lock"
    with pytest.raises(RuntimeError), one_at_a_time(lock):
        raise RuntimeError
    with one_at_a_time(lock) as free:
        assert free
