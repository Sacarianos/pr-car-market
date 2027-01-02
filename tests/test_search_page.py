"""One saved results page in, ad numbers and prices out."""

from pathlib import Path

import pytest

from car_market.search_page import (
    EmptySearchError,
    NoAdsError,
    SearchPage,
    SearchPageError,
    parse_search,
)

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


def test_a_price_that_moved_is_an_error_and_not_an_ad_without_one() -> None:
    """Read as "no price", every ad would look changed and get opened."""
    price = b'class="Tahoma14BrownNound">$'
    assert RESULTS.count(price) == 2
    with pytest.raises(SearchPageError, match="price"):
        parse_search(RESULTS.replace(price, b'class="new-price">$'))
    with pytest.raises(SearchPageError, match="price"):
        parse_search(RESULTS.replace(price, b'class="new-price">$', 1))


TOP, _, REST = RESULTS.partition(b'<tr align="center" valign="middle">')
WITHOUT_PRICE = REST.split(b"<!-- end of ad -->")[2]


def without_prices(ads: int) -> bytes:
    rows = [
        WITHOUT_PRICE.replace(b"10000003", str(10000100 + number).encode()) for number in range(ads)
    ]
    return TOP.replace(b"1 al 3 de 3", f"1 al {ads} de {ads}".encode()) + b"".join(rows)


def test_many_ads_and_not_one_price_is_an_error() -> None:
    assert set(parse_search(without_prices(4)).prices.values()) == {None}
    with pytest.raises(SearchPageError, match="price"):
        parse_search(without_prices(5))


def test_the_last_pages_of_a_search_can_be_all_ads_without_a_price() -> None:
    """The site shows those ads at the end. The pages before had prices, in the same design."""
    assert len(parse_search(without_prices(5), priced_before=True).prices) == 5


def test_an_ad_listed_twice_takes_two_places() -> None:
    twice = RESULTS.replace(b"10000002", b"10000001")
    assert parse_search(twice).prices.keys() == {10000001, 10000003}


def test_a_page_that_repeats_many_ads_is_an_error() -> None:
    page = without_prices(5)
    for number in range(4):
        page = page.replace(str(10000100 + number).encode(), b"10000104")
    with pytest.raises(SearchPageError, match="4 of the 5 ads are repeated"):
        parse_search(page, priced_before=True)


def test_a_search_that_counts_zero_ads_is_empty() -> None:
    with pytest.raises(EmptySearchError):
        parse_search(TOP.replace(b"1 al 3 de 3", b"0 al 0 de 0"))
    for odd in (TOP, TOP.replace(b"1 al 3 de 3", b"new design")):
        with pytest.raises(NoAdsError) as error:
            parse_search(odd)
        assert not isinstance(error.value, EmptySearchError)
