"""Ad pages in, typed records out. The fixtures are made up and copy the real structure."""

from datetime import date
from pathlib import Path

import pytest

from car_market.ad_page import Ad, AdPageError, parse_ad

FIXTURES = Path(__file__).parent / "fixtures"
PHOTOS = "https://example.test/PP/T/2026/3/7/"


def load(name: str) -> bytes:
    return (FIXTURES / f"{name}.html").read_bytes()


def test_dealer_ad() -> None:
    assert parse_ad(load("ad_dealer")) == Ad(
        ad_id=10000001,
        title="2021 Ram 1500 Big Horn, X100",
        make_id=89,
        make="RAM",
        model_id=1860,
        model="1500",
        year=2021,
        price=31500,
        price_note="Liquidación",
        mileage=45210,
        transmission="Automatica",
        fuel=None,
        condition="Usado",
        town="Camuy",
        vehicle_type_id=12,
        dealer_id=501,
        seller_name="AUTOS DE PRUEBA",
        phones=("7875550101",),
        inbox_id=7001,
        description="Automática, pantalla de 12”.",
        photo_urls=(f"{PHOTOS}a_Big.jpg", f"{PHOTOS}b_Big.jpg", f"{PHOTOS}c_Big.jpg"),
        photo_date=date(2026, 3, 7),
        warnings=(),
    )


def test_private_ad() -> None:
    ad = parse_ad(load("ad_private"))
    assert ad.dealer_id == 0
    assert ad.seller_name == "Persona Ficticia"
    assert (ad.make, ad.model, ad.year) == ("Toyota", "Yaris", 2015)
    assert (ad.price, ad.price_note) == (7900, None)
    assert ad.description == "buenas condiciones"
    assert ad.photo_urls == ("https://example.test/FF/T/2026/12/4/d_Big.jpg",)
    assert ad.photo_date == date(2026, 12, 4)


def test_a_dealer_number_can_be_negative() -> None:
    page = (FIXTURES / "ad_dealer.html").read_bytes()
    assert parse_ad(page.replace(b"10000001, 501,", b"10000001, -20671,")).dealer_id == -20671


def test_the_page_of_a_removed_ad_is_not_an_ad() -> None:
    """It still names the ad and the dealer. A seller's own words don't count."""
    page = (FIXTURES / "ad_dealer.html").read_bytes()
    removed = page.replace(b"<body>", b'<body><span class="esp">Anuncio no disponible</span>')
    with pytest.raises(AdPageError, match="Anuncio no disponible"):
        parse_ad(removed)
    assert parse_ad(page.replace(b"<body>", b"<body><p>Anuncio no disponible hoy</p>"))


def test_missing_values_are_null() -> None:
    page = (
        load("ad_private")
        .replace(b"$7,900", b"")
        .replace(b"Millaje - 81000", b"Millaje - ")
        .replace(b"Transmision Automatica", b"")
        .replace(b"buenas  condiciones", b"")
    )
    ad = parse_ad(page)
    assert (ad.price, ad.mileage, ad.transmission, ad.description) == (None, None, None, None)
    assert ad.town == "Dorado"


def test_dollar_amount_in_the_title_is_not_the_price() -> None:
    page = load("ad_private").replace(b"<strong>Toyota yaris 2015", b"<strong>$500 pronto yaris")
    ad = parse_ad(page)
    assert ad.title == "$500 pronto yaris"
    assert ad.price == 7900


@pytest.mark.parametrize(
    ("good", "bad", "field"),
    [
        (b"$7,900", b"$,", "price"),
        (b"Millaje - 81000", b"Millaje - ,", "mileage"),
        (b"/T/2026/12/4/", b"/T/2026/0/0/", "photo_date"),
        (b"TipoC=1", b"TipoC=", "vehicle_type_id"),
        (b"TipoC=1", b"TipoC=1x", "vehicle_type_id"),
        (b"Usado_Small.png", b"mystery.png", "condition"),
    ],
)
def test_a_malformed_optional_value_is_null(good: bytes, bad: bytes, field: str) -> None:
    page = load("ad_private")
    assert good in page
    ad = parse_ad(page.replace(good, bad))
    assert getattr(ad, field) is None
    assert ad.ad_id == 10000002


def test_new_car_with_blank_mileage() -> None:
    ad = parse_ad(load("ad_new"))
    assert (ad.condition, ad.mileage, ad.warnings) == ("Nuevo", None, ())
    assert (ad.price, ad.price_note) == (38500, "Pregunte por Prueba")


def test_hybrid() -> None:
    ad = parse_ad(load("ad_hybrid"))
    assert (ad.fuel, ad.price, ad.condition) == ("Hibrido", 21300, "Usado")


@pytest.mark.parametrize(
    ("badge", "warning"),
    [
        (b'<img src="https://example.test/mystery.png" />', "unknown condition badge: mystery.png"),
        (b'<img src="https://[bad/mystery.png" />', "unknown condition badge: mystery.png"),
        (b"<img />", "unknown condition badge: image with no file name"),
        (b"", "no condition badge"),
        (
            b'<img src="/Usado_Small.png" /><img src="/trans_listing_new_car_no_backg.png" />',
            "more than one condition badge: Usado_Small.png, trans_listing_new_car_no_backg.png",
        ),
    ],
)
def test_an_unclear_badge_is_null_with_a_warning(badge: bytes, warning: str) -> None:
    good = (
        b'<img src="https://example.test/trans_listing_new_car_no_backg.png"'
        b' alt="Brand New Frontier" />'
    )
    page = load("ad_new")
    assert good in page
    ad = parse_ad(page.replace(good, badge))
    assert ad.condition is None
    assert ad.warnings == (warning,)


def test_a_badge_in_nested_spans_counts_once() -> None:
    page = load("ad_new")
    badge = (
        b'<img src="https://example.test/trans_listing_new_car_no_backg.png"'
        b' alt="Brand New Frontier" />'
    )
    assert badge in page
    ad = parse_ad(page.replace(badge, b'<span class="Tahoma14blacknound">' + badge + b"</span>"))
    assert (ad.condition, ad.warnings) == ("Nuevo", ())


@pytest.mark.parametrize(
    "price",
    [
        *(b"$ call", b"$7.900", b"$7,90", b"$7,9000", b"$7900.5", b"$", b"7,900", b"$7,900,"),
        *(b"$7 900", b"$7, 900", b"$7'900", b"$7K", b"$7 mil", b"$7-900", b"$7,900 o mejor oferta"),
    ],
)
def test_an_odd_price_is_null_with_a_warning(price: bytes) -> None:
    ad = parse_ad(load("ad_private").replace(b"$7,900", price))
    assert (ad.price, ad.price_note) == (None, None)
    assert ad.warnings == (f"price not understood: {price.decode()}",)


@pytest.mark.parametrize(
    ("text", "price", "note"),
    [
        (b"$7900", 7900, None),
        (b"$7,900.00", 7900, None),
        (b"$1,234,567", 1234567, None),
        (b"$419 , 787-555-0100", 419, "787-555-0100"),
        (b"$7,900 , $500 pronto", 7900, "$500 pronto"),
    ],
)
def test_a_clean_price_is_read_without_a_warning(text: bytes, price: int, note: str | None) -> None:
    ad = parse_ad(load("ad_private").replace(b"$7,900", text))
    assert (ad.price, ad.price_note, ad.warnings) == (price, note, ())


@pytest.mark.parametrize(
    ("text", "note"),
    [
        *((b"", None), (b"Llame hoy!", "Llame hoy!"), (b"Precio 7,900", "Precio 7,900")),
        *((b"1 solo dueno", "1 solo dueno"), (b"4x4 como nuevo", "4x4 como nuevo")),
        *((b"787-555-0100", "787-555-0100"), (b"787.555.0100", "787.555.0100")),
        *((b"7875550100", "7875550100"), (b"2 llaves , 4x4", "2 llaves , 4x4")),
    ],
)
def test_an_ad_without_a_price_has_only_the_note(text: bytes, note: str | None) -> None:
    ad = parse_ad(load("ad_private").replace(b"$7,900", text))
    assert (ad.price, ad.price_note, ad.warnings) == (None, note, ())


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        (b"$ call , 787-555-0100", "$ call"),
        (b"7,900 , 787-555-0100", "7,900"),
        (b"$ call 787-555-0100", "$ call [phone]"),
        (b"$7,900, (787) 555-0100", "$7,900, ([phone]"),
        (
            b"$ call me any day after work at 787-555-0100",
            "$ call me any day after work at [phone]",
        ),
    ],
)
def test_the_price_warning_leaves_out_the_note_and_phones(text: bytes, shown: str) -> None:
    ad = parse_ad(load("ad_private").replace(b"$7,900", text))
    assert (ad.price, ad.warnings) == (None, (f"price not understood: {shown}",))


HUGE = b"9" * 5000  # Too long for SQLite, and for int() itself.


@pytest.mark.parametrize(
    ("good", "bad", "field"),
    [
        (b"$7,900", b"$" + HUGE, "price"),
        (b"Millaje - 81000", b"Millaje - " + HUGE, "mileage"),
        (b"TipoC=1", b"TipoC=" + HUGE, "vehicle_type_id"),
        (b"7002, 4)", HUGE + b", 4)", "inbox_id"),
    ],
)
def test_an_absurdly_long_number_is_null_with_a_warning(
    good: bytes, bad: bytes, field: str
) -> None:
    page = load("ad_private")
    assert good in page
    ad = parse_ad(page.replace(good, bad))
    assert getattr(ad, field) is None
    assert ad.warnings == (f"{field} has 5000 digits",)


@pytest.mark.parametrize(
    ("good", "bad"),
    [
        (b"AddDataLog(1, 10000002, 0", b"AddDataLog(1, " + HUGE + b", 0"),
        (b"AddDataLog(1, 10000002, 0", b"AddDataLog(1, 10000002, " + HUGE),
        (b"Marca=49", b"Marca=" + HUGE),
    ],
)
def test_an_absurdly_long_required_number_is_an_error(good: bytes, bad: bytes) -> None:
    page = load("ad_private")
    assert good in page
    with pytest.raises(AdPageError, match="has 5000 digits"):
        parse_ad(page.replace(good, bad))


def test_a_broken_year_link_is_an_error() -> None:
    page = load("ad_private")
    good = b'href="/UDTListMarcaModeloY.asp'
    assert good in page
    with pytest.raises(AdPageError, match="broken year link"):
        parse_ad(page.replace(good, b'href="http://[x/UDTListMarcaModeloY.asp'))


def test_description_never_fills_a_missing_field() -> None:
    page = (
        load("ad_private")
        .replace(b"$7,900", b"")
        .replace(b"Transmision Automatica", b"")
        .replace(b'Tahoma14blacknound">buenas', b'Tahoma14blacknound">$419 mensual')
    )
    assert parse_ad(page).price is None
    page = page.replace(b"$419 mensual", b"Standard")
    assert parse_ad(page).transmission is None


def test_standard_transmission() -> None:
    page = load("ad_private").replace(b"Transmision Automatica", b"Standard")
    assert parse_ad(page).transmission == "Standard"


def test_page_that_is_not_an_ad_is_an_error() -> None:
    with pytest.raises(AdPageError, match="not an ad page"):
        parse_ad(load("forbidden"))


def test_missing_required_field_is_an_error() -> None:
    page = load("ad_private").replace(b"Marca=49", b"Marca=")
    with pytest.raises(AdPageError, match="Marca"):
        parse_ad(page)


def test_one_page_can_mix_two_encodings() -> None:
    page = (
        load("ad_private")
        .replace(b"Toyota yaris 2015", "Toyota híbrido, SÓLO “hoy” Á".encode())
        .replace(b"Pueblo: Dorado", "Pueblo: Bayamón".encode())
        .replace(b"buenas  condiciones", "año nuevo, 12”".encode("windows-1252"))
    )
    ad = parse_ad(page)
    assert ad.title.startswith("Toyota híbrido, SÓLO “hoy” Á")
    assert (ad.town, ad.description) == ("Bayamón", "año nuevo, 12”")
