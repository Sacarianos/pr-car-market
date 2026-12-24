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
        price_label="Liquidación",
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
    )


def test_private_ad() -> None:
    ad = parse_ad(load("ad_private"))
    assert ad.dealer_id == 0
    assert ad.seller_name == "Persona Ficticia"
    assert (ad.make, ad.model, ad.year) == ("Toyota", "Yaris", 2015)
    assert (ad.price, ad.price_label) == (7900, None)
    assert ad.description == "buenas condiciones"
    assert ad.photo_urls == ("https://example.test/FF/T/2026/12/4/d_Big.jpg",)
    assert ad.photo_date == date(2026, 12, 4)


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
        (b'name="Usado" ', b"", "condition"),
    ],
)
def test_a_malformed_optional_value_is_null(good: bytes, bad: bytes, field: str) -> None:
    page = load("ad_private")
    assert good in page
    ad = parse_ad(page.replace(good, bad))
    assert getattr(ad, field) is None
    assert ad.ad_id == 10000002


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
