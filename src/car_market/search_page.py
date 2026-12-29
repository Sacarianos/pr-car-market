"""Turn one search results page into ad numbers and prices. No network."""

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from car_market.ad_page import read_price
from car_market.page_text import page_text

# About 1 ad in 14 has no price, so this many on one page and not one price is no accident.
MOST_ALL_WITHOUT_PRICE = 4


class SearchPageError(ValueError):
    """The page is not a results page we can read whole."""


class NoAdsError(SearchPageError):
    """The page shows no ads. We never saw a real empty search, so it could also be a block."""


@dataclass(frozen=True)
class SearchPage:
    first: int  # The place of its first ad in the whole list, from 1.
    total: int  # The site stops counting at 3,000.
    prices: dict[int, int | None]  # By ad id. None when no price is shown or it can't be read.
    warnings: tuple[str, ...]


def parse_search(html: bytes) -> SearchPage:
    source = page_text(html)
    count = re.search(r">\s*(\d[\d,]*) al (\d[\d,]*) de (\d[\d,]*)\s*<", source)
    if count is None:
        raise NoAdsError("no count of ads")
    prices: dict[int, int | None] = {}
    warnings: list[str] = []
    priced = 0
    # Only links to an ad are read, so a price in a banner or a dealer's name is never taken.
    for link in BeautifulSoup(source, "html.parser").select('a[href*="AutoNumAnuncio="]'):
        ad = re.search(r"UDTransDetail\.asp\?AutoNumAnuncio=([1-9]\d{0,11})$", str(link["href"]))
        if ad is None:
            continue
        ad_id = int(ad[1])
        is_title = "Tahoma17Blacknounder" in (link.get("class") or [])
        if is_title:
            prices.setdefault(ad_id, None)
        shown = link.select_one("span.Tahoma14BrownNound")
        if shown is None and not is_title and "$" in link.get_text():
            raise SearchPageError(f"the price of ad {ad_id} is not where it was")
        priced += shown is not None
        if shown is not None and ad_id in prices:
            found: list[str] = []
            prices[ad_id] = read_price(shown.get_text(" ", strip=True), found)
            warnings += [f"ad {ad_id}: {text}" for text in found]
    if not prices:
        raise NoAdsError("no ads")
    first, last, total = (int(number.replace(",", "")) for number in count.groups())
    expected = min(last, total) - first + 1
    if len(prices) != expected:  # An ad we don't see would look removed.
        raise SearchPageError(f"{len(prices)} ads instead of {expected}")
    if not priced and len(prices) > MOST_ALL_WITHOUT_PRICE:
        raise SearchPageError(f"none of the {len(prices)} ads has a price")
    return SearchPage(first, total, prices, tuple(warnings))
