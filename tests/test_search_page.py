"""One saved results page in, ad numbers and prices out."""

from pathlib import Path

import pytest

from car_market.search_page import SearchPage, SearchPageError, parse_search

FIXTURES = Path(__file__).parent / "fixtures"
RESULTS = (FIXTURES / "search.html").read_bytes()


def test_every_ad_has_its_own_price_and_none_is_guessed() -> None:
    prices = {10000001: 17995, 10000002: 7900, 10000003: None}
    assert parse_search(RESULTS) == SearchPage(first=1, total=3, prices=prices, warnings=())


def test_big_totals_can_have_commas() -> None:
    page = parse_search(RESULTS.replace(b"1 al 3 de 3", b"1,201 al 1,203 de 2,950"))
    assert (page.first, page.total) == (1201, 2950)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        (FIXTURES / "forbidden.html").read_bytes(),
        (FIXTURES / "ad_private.html").read_bytes(),
        RESULTS.replace(b" al ", b" - "),
        RESULTS.replace(b"Tahoma17Blacknounder", b"new-design"),
        RESULTS.replace(b"Tahoma17Blacknounder", b"new-design", 1),  # One of the three is lost.
    ],
)
def test_anything_else_is_an_error(body: bytes) -> None:
    with pytest.raises(SearchPageError):
        parse_search(body)
