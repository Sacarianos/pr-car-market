import csv
import gzip
import io
import shutil
from pathlib import Path

import pytest

from car_market.cli import main


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out == "car-market 0.1.0\n"


def test_no_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert capsys.readouterr().out.startswith("usage: car-market")


FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_prints_a_row_per_ad_and_counts_failures(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("ad_dealer", "ad_private", "forbidden"):
        shutil.copy(FIXTURES / f"{name}.html", tmp_path)
    assert main(["parse", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    rows = list(csv.DictReader(io.StringIO(captured.out)))
    assert [(row["ad_id"], row["price"], row["fuel"]) for row in rows] == [
        ("10000001", "31500", ""),
        ("10000002", "7900", ""),
    ]
    assert rows[0]["photo_urls"].count(" ") == 2
    assert "forbidden.html: not an ad page" in captured.err
    assert "2 parsed, 1 failed" in captured.err


def test_parse_succeeds_when_every_page_parses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copy(FIXTURES / "ad_dealer.html", tmp_path)
    assert main(["parse", str(tmp_path)]) == 0
    assert "1 parsed, 0 failed" in capsys.readouterr().err


def test_parse_shows_and_counts_warnings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = (FIXTURES / "ad_dealer.html").read_bytes()
    (tmp_path / "odd.html").write_bytes(page.replace(b"Usado_Small.png", b"mystery.png"))
    shutil.copy(FIXTURES / "ad_new.html", tmp_path)
    assert main(["parse", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    rows = list(csv.DictReader(io.StringIO(captured.out)))
    assert [(row["condition"], row["warnings"]) for row in rows] == [
        ("Nuevo", ""),
        ("", "unknown condition badge: mystery.png"),
    ]
    assert "odd.html: ad 10000001: unknown condition badge: mystery.png" in captured.err
    assert "2 parsed, 0 failed, 1 with warnings" in captured.err


def test_parse_fails_on_a_folder_with_no_pages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["parse", str(tmp_path)]) == 1
    assert "no .html or .html.gz files" in capsys.readouterr().err


def test_parse_reads_compressed_pages(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    page = (FIXTURES / "ad_dealer.html").read_bytes()
    (tmp_path / "10000001.html.gz").write_bytes(gzip.compress(page))
    assert main(["parse", str(tmp_path)]) == 0
    assert "10000001" in capsys.readouterr().out


def test_scrape_does_nothing_without_live(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scrape", "--start", "10000001"]) == 1
    assert "--live" in capsys.readouterr().err
