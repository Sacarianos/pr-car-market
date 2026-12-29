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


def test_a_price_that_moved_is_an_error_and_not_an_ad_without_one() -> None:
    """Read as "no price", every ad would look changed and get opened."""
    price = b'class="Tahoma14BrownNound">$'
    assert RESULTS.count(price) == 2
    with pytest.raises(SearchPageError, match="price"):
        parse_search(RESULTS.replace(price, b'class="new-price">$'))
    with pytest.raises(SearchPageError, match="price"):
        parse_search(RESULTS.replace(price, b'class="new-price">$', 1))


def test_many_ads_and_not_one_price_is_an_error() -> None:
    top, _, rest = RESULTS.partition(b'<tr align="center" valign="middle">')
    row = rest.split(b"<!-- end of ad -->")[2]

    def page(ads: int) -> bytes:
        rows = [row.replace(b"10000003", str(10000100 + number).encode()) for number in range(ads)]
        return top.replace(b"1 al 3 de 3", f"1 al {ads} de {ads}".encode()) + b"".join(rows)

    assert set(parse_search(page(4)).prices.values()) == {None}
    with pytest.raises(SearchPageError, match="price"):
        parse_search(page(5))
