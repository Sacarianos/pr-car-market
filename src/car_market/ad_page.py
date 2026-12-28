"""Turn one saved ad page into a typed record. No network."""

import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup, Tag

# An allowlist by image file name. The new-car badge has no name or id to go by.
CONDITION_BADGES = {
    "Usado_Small.png": "Usado",
    "trans_listing_new_car_no_backg.png": "Nuevo",
}

MAX_DIGITS = 18  # What fits in a 64-bit database column.


class AdPageError(ValueError):
    """The page is not an ad, or a field every ad has is missing."""


class RemovedAdError(AdPageError):
    """The site says the ad isn't available. `ad_id` is the ad the page names, if any."""

    def __init__(self, ad_id: int | None) -> None:
        super().__init__("not an ad page: Anuncio no disponible")
        self.ad_id = ad_id


@dataclass(frozen=True)
class Ad:
    ad_id: int
    title: str
    make_id: int
    make: str
    model_id: int
    model: str
    year: int
    price: int | None
    price_note: str | None  # Free text the seller types after the price.
    mileage: int | None
    transmission: str | None
    fuel: str | None
    condition: str | None
    town: str | None
    vehicle_type_id: int | None
    dealer_id: int  # 0 = private seller
    seller_name: str | None
    phones: tuple[str, ...]
    inbox_id: int | None
    description: str | None
    photo_urls: tuple[str, ...]
    photo_date: date | None  # Upload date of the first photo. Sellers reuse photos.
    warnings: tuple[str, ...]  # Fields left null because the page was unclear.


def parse_ad(html: bytes) -> Ad:
    # A few footer bytes are not valid windows-1252, so a strict decode would reject every page.
    source = html.decode("windows-1252", errors="replace")
    # Some dealers have a negative number.
    ids = re.search(r"AddDataLog\(\s*1\s*,\s*(\d+)\s*,\s*(-?\d+)\s*,", source)
    if re.search(r">\s*Anuncio no disponible\s*</span>", source):
        raise RemovedAdError(int(ids[1]) if ids else None)
    if ids is None:
        raise AdPageError("not an ad page: no AddDataLog call")
    soup = BeautifulSoup(source, "html.parser")

    year_link = _require(soup, 'a[href*="UDTListMarcaModeloY.asp"]')
    try:
        query = parse_qs(urlsplit(str(year_link["href"])).query)
    except ValueError as error:
        raise AdPageError(f"broken year link: {error}") from error
    make, dash, model = _text(
        _require(soup, 'a.Tahoma14blacknound[href*="UDTransListingADV.asp?Modelo="]')
    ).partition(" - ")
    if not dash:
        raise AdPageError(f"make and model not split by a dash: {make!r}")

    spans = _detail_spans(year_link)
    lines = [_text(span) for span in spans]
    warnings: list[str] = []
    condition = _condition(spans, warnings)
    price, price_note = _price(lines[0] if lines else "", warnings)
    mileage = _first_match(r"Millaje - (\d[\d,]*)$", lines)
    # This span also wraps the town.
    transmission = _first_match(r"(?:Transmision )?(Automatica|Standard)\b", lines)
    town = _first_match(r"Pueblo: (.+)", lines)
    inbox = re.search(r"openInboxModal\(\s*\d+\s*,.*?,\s*(\d+)\s*,\s*\d+\s*\)", source)
    photo_urls = tuple(
        dict.fromkeys(str(a["href"]) for a in soup.select('a#Trans[href], a[data-zoom-id="Trans"]'))
    )

    return Ad(
        ad_id=_required_int(ids[1], "ad_id"),
        title=_text(_require(soup, "span.Tahoma14blacknound > strong")),
        make_id=_query_int(query, "Marca"),
        make=make,
        model_id=_query_int(query, "Modelo"),
        model=model,
        year=_query_int(query, "FromYear"),
        price=_optional_int(price, "price", warnings),
        price_note=price_note,
        mileage=_optional_int(mileage, "mileage", warnings),
        transmission=transmission[1] if transmission else None,
        fuel=_fuel(year_link),
        condition=condition,
        town=town[1] if town else None,
        vehicle_type_id=_optional_int(_vehicle_type(soup), "vehicle_type_id", warnings),
        dealer_id=_required_int(ids[2], "dealer_id"),
        seller_name=_optional_text(soup, ".contact-card__seller span"),
        phones=tuple(
            dict.fromkeys(
                str(a["href"]).removeprefix("tel:")
                for a in soup.select('.contact-card a[href^="tel:"]')
            )
        ),
        inbox_id=_optional_int(inbox, "inbox_id", warnings),
        description=_optional_text(soup, "span.comment.more"),
        photo_urls=photo_urls,
        photo_date=_photo_date(photo_urls),
        warnings=tuple(warnings),
    )


def _text(tag: Tag) -> str:
    return " ".join(tag.get_text().split())


def _detail_spans(year_link: Tag) -> list[Tag]:
    """The spans after the title and before the description, both of which sellers type freely."""
    spans: list[Tag] = []
    for span in year_link.find_all_next("span"):
        classes = span.get_attribute_list("class")
        if "comment" in classes:
            break
        if "Tahoma14blacknound" in classes:
            spans.append(span)
    return spans


def _require(soup: BeautifulSoup, selector: str) -> Tag:
    tag = soup.select_one(selector)
    if tag is None:
        raise AdPageError(f"missing on the page: {selector}")
    return tag


def _optional_text(soup: BeautifulSoup, selector: str) -> str | None:
    tag = soup.select_one(selector)
    return (_text(tag) or None) if tag else None


def _first_match(pattern: str, lines: list[str]) -> re.Match[str] | None:
    return next((m for line in lines if (m := re.match(pattern, line))), None)


def _price(text: str, warnings: list[str]) -> tuple[re.Match[str] | None, str | None]:
    """The amount and the seller's note, from the text right after the year. The site writes
    `$12,345 , note`, or only the note when the ad has no price."""
    match = re.match(r"\$\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?(?:\s+,(.*))?$", text)
    if match:
        return match, (match[2] or "").strip(" ,") or None
    # A `$` or a bare amount means a price. Guessing would put a wrong one in stats. A note can
    # start with a digit too, like `1 solo dueno` or a phone number.
    if re.match(r"\$|(?:\d{1,3}(?:[,.]\d{3})+|\d{1,7})(?:[,.]\d{1,2})?(?:\s+,|$)", text):
        shown = re.sub(r"\d{3}\D{0,2}\d{3}\D{0,2}\d{4}", "[phone]", text.split(" ,")[0])
        warnings.append(f"price not understood: {shown[:40]}")
        return None, None
    return None, text.strip(" ,") or None


def read_price(text: str) -> int | None:
    """The amount in a price by itself. None when there is none, or it can't be read."""
    warnings: list[str] = []
    return _optional_int(_price(text.strip(), warnings)[0], "price", warnings)


def _optional_int(match: re.Match[str] | None, name: str, warnings: list[str]) -> int | None:
    if match is None:
        return None
    try:
        return _required_int(match[1], name)
    except AdPageError as error:
        warnings.append(str(error))
        return None


def _required_int(text: str, name: str) -> int:
    digits = text.replace(",", "")
    if len(digits) > MAX_DIGITS:
        raise AdPageError(f"{name} has {len(digits)} digits")
    return int(digits)


def _query_int(query: dict[str, list[str]], name: str) -> int:
    value = query.get(name, [""])[0]
    if not value.isdecimal():
        raise AdPageError(f"{name} is not a number: {value!r}")
    return _required_int(value, name)


def _fuel(year_link: Tag) -> str | None:
    """The spec puts fuel between the year and the price."""
    after = year_link.next_sibling
    return (" ".join(str(after).split()).strip(" ,") or None) if after else None


def _condition(spans: list[Tag], warnings: list[str]) -> str | None:
    """The condition, plus a warning when the badge doesn't settle it."""
    # Spans nest, so the same image can turn up twice.
    images = {id(image): image for span in spans for image in span.find_all("img")}.values()
    names = [
        str(image.get("src", "")).partition("?")[0].rpartition("/")[2] or "image with no file name"
        for image in images
    ]
    if not names:
        warnings.append("no condition badge")
        return None
    if len(names) > 1:
        warnings.append(f"more than one condition badge: {', '.join(names)}")
        return None
    if names[0] not in CONDITION_BADGES:
        warnings.append(f"unknown condition badge: {names[0]}")
        return None
    return CONDITION_BADGES[names[0]]


def _vehicle_type(soup: BeautifulSoup) -> re.Match[str] | None:
    link = soup.select_one('a[href*="UDTListCategoria.asp?TipoC="]')
    return re.search(r"[?&]TipoC=(\d+)(?:&|$)", str(link["href"])) if link else None


def _photo_date(photo_urls: tuple[str, ...]) -> date | None:
    match = re.search(r"/T/(\d{4})/(\d{1,2})/(\d{1,2})/", photo_urls[0]) if photo_urls else None
    if match is None:
        return None
    try:
        return date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:
        return None  # Not a real date, such as month 0.
