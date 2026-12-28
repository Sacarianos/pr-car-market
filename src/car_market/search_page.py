"""Turn one search results page into ad numbers and prices. No network."""

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from car_market.ad_page import read_price


class SearchPageError(ValueError):
    """The page is not a results page with ads."""


@dataclass(frozen=True)
class SearchPage:
    first: int  # The place of its first ad in the whole list, from 1.
    total: int  # The site stops counting at 3,000.
    prices: dict[int, int | None]  # By ad id. None when no price is shown or it can't be read.


def parse_search(html: bytes) -> SearchPage:
    source = html.decode("windows-1252", errors="replace")
    count = re.search(r">\s*(\d[\d,]*) al \d[\d,]* de (\d[\d,]*)\s*<", source)
    if count is None:
        raise SearchPageError("no count of ads")
    prices: dict[int, int | None] = {}
    # Only links to an ad are read, so a price in a banner or a dealer's name is never taken.
    for link in BeautifulSoup(source, "html.parser").select('a[href*="AutoNumAnuncio="]'):
        ad = re.search(r"UDTransDetail\.asp\?AutoNumAnuncio=([1-9]\d{0,11})$", str(link["href"]))
        if ad is None:
            continue
        ad_id = int(ad[1])
        if "Tahoma17Blacknounder" in (link.get("class") or []):
            prices.setdefault(ad_id, None)
        shown = link.select_one("span.Tahoma14BrownNound")
        if shown is not None and ad_id in prices:
            prices[ad_id] = read_price(shown.get_text(" ", strip=True))
    if not prices:
        raise SearchPageError("no ads")
    first, total = (int(number.replace(",", "")) for number in count.groups())
    return SearchPage(first, total, prices)
