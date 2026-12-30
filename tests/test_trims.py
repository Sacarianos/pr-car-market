"""The trim of an ad, from made-up titles and descriptions."""

from pathlib import Path

import pytest
from test_clean import database

from car_market.clean import clean_ads
from car_market.market import PriceRange, TrimCount, TrimPrices, count_trims, trim_prices
from car_market.trims import BRONCO, MODELS, find_trim, is_sport

COROLLA, F150, TACOMA, RAV4 = (49, 717), (18, 982), (49, 713), (49, 709)
RAM, ROGUE, OUTLANDER = (89, 1860), (36, 893), (35, 1198)
WRANGLER, CHEROKEE, TUCSON = (26, 1097), (26, 1091), (22, 1057)


def test_ten_models_have_a_list() -> None:
    ten = {COROLLA, F150, TACOMA, RAV4, RAM, ROGUE, OUTLANDER, WRANGLER, CHEROKEE, TUCSON}
    assert set(MODELS) == ten


@pytest.mark.parametrize(
    ("model", "title", "trim"),
    [
        (COROLLA, "Toyota Corolla LE 2024", "LE"),
        (COROLLA, "2025 TOYOTA COROLLA HATCHBACK SE", "SE"),
        (COROLLA, "Corolla 2010 tipo S $7,500", "S"),
        (COROLLA, "COROLLA / LE / SOLO 11MIL MILLAS", "LE"),
        (COROLLA, "SE", "SE"),
        (COROLLA, "XSE", "XSE"),
        (OUTLANDER, "2024 Mitsubishi Outlander ES", "ES"),
        (OUTLANDER, "OUTLANDER ES 2022", "ES"),
        (F150, "FORD F-150 XL 4X4", "XL"),
        (F150, "Ford F150 King Ranch", "KING RANCH"),
        (TACOMA, "Tacoma TRD Off-Road 2022", "TRD OFF ROAD"),
        (TACOMA, "Toyota Tacoma TRDSPORT", "TRD SPORT"),
        (RAV4, "Toyota Rav 4 LE 2016", "LE"),
        (RAM, "RAM BIGHORN 1500", "BIG HORN"),
        (WRANGLER, "Jeep Wrangler 2015 4 x 4 Rubicon", "RUBICON"),
        (RAV4, "Toyota RAV4 Prime XSE 2021", "PRIME XSE"),
        (RAV4, "Toyota RAV4 Prime 2021", "PRIME"),
        (ROGUE, "Nissan Rouge SV 2023", "SV"),
        (CHEROKEE, "Jeep Grand Cherokee L Limited 2021", "LIMITED"),
        (TUCSON, "Hyundai Tucson SEL", "SEL"),
        (WRANGLER, "Jeep Wrangler X 2008", "X"),
        (WRANGLER, "Jeep Wrangler Rubicon X 4x4", "RUBICON X"),
        (F150, "Ford F-150 Raptor R 2023", "RAPTOR R"),
        (TACOMA, "Tacoma SR-5 2015", "SR5"),
        (TACOMA, "Tacoma SR 5 2015", "SR5"),
        (TACOMA, "Tacoma SR.5 2015", "SR5"),
        (TACOMA, "Tacoma SR 2015", "SR"),
        (ROGUE, "Nissan Rogue S.V. 2020", "SV"),
        (ROGUE, "Rogue S.L.2020", "SL"),
        (COROLLA, "Corolla 2014 S.E.", "SE"),
        (COROLLA, "Corolla XLE se vende", "XLE"),
        (RAV4, "RAV4 L.E. 2015", "LE"),
        (WRANGLER, "Jeep Wrangler Rubicon X 2024 $70,000", "RUBICON X"),
    ],
)
def test_a_trim_in_the_title(model: tuple[int, int], title: str, trim: str) -> None:
    assert find_trim(*model, title, None) == trim


@pytest.mark.parametrize(
    ("model", "title"),
    [
        (COROLLA, "Toyota Corolla 2018"),
        (COROLLA, "Se vende Toyota Corolla 2018"),
        (COROLLA, "Toyota Corolla 2018 se vende"),
        (COROLLA, "Corolla 2014 std se cambia"),
        (COROLLA, "Corolla le falta el motor"),
        (COROLLA, "El auto más vendido"),  # Without its accent, MÁS must not leave an S.
        (COROLLA, "Toyota Corolla 2022 1.8 L"),
        (COROLLA, "Toyota Corolla LE o SE"),  # Two trims.
        (COROLLA, "Toyota Corolla Cross LE 2022"),  # Another car.
        (OUTLANDER, "Outlander es ideal para la familia"),
        (OUTLANDER, "Outlander es nuevo"),
        (OUTLANDER, "OUTLANDER ES AUTOMATICA"),
        (OUTLANDER, "La Outlander es 2019"),
        (RAM, "Ram 2500 Rebel 2024"),
        (WRANGLER, "Jeep Wrangler 2015 4 x 4"),
        (COROLLA, "Corolla 2010 1,8 L"),
        (F150, "Ford F-250 Lariat"),
        (TACOMA, "Toyota Tacoma TRD 4x4"),  # It doesn't say which TRD.
        (WRANGLER, "Jeep Wrangler Sahara Rubicon"),
        (COROLLA, "Corolla 2014 se le dañó el motor"),
        (COROLLA, "Corolla se para"),
        (RAV4, "RAV4 2014 se le dañó el motor"),
        (WRANGLER, "Wrangler 2008 x $12,000"),  # The x is "por".
        (WRANGLER, "Wrangler 2008 x solo $12,000"),
        (WRANGLER, "Jeep Wrangler Rubicon x $30,000"),  # A Rubicon, or a Rubicon X.
        (COROLLA, "Toyota Corolla 2014 2 L"),
        (OUTLANDER, "Mitsubishi Outlander 2019, Es 4x4"),
        (OUTLANDER, "OUTLANDER 2019 ES 4 CILINDROS"),
        (OUTLANDER, "Outlander SEL y Outlander Sport"),
        (COROLLA, "Corolla LE / SE 2024"),
        (COROLLA, "Corolla LE, SE"),
        (ROGUE, "Rogue SV, S / SL"),
        (RAV4, "RAV4 Prime se vende"),  # Not a PRIME SE.
        (WRANGLER, "Wrangler Rubicon x partes"),
        (WRANGLER, "Wrangler Rubicon x no usar"),
        (WRANGLER, "Wrangler 1995 x 2000"),
        (WRANGLER, "Wrangler 2012 x: 15,000"),
        (WRANGLER, "Wrangler 2012 x\n15,000"),
        (WRANGLER, "Wrangler Sport S-Tronic"),
        (WRANGLER, "Wrangler X y Rubicon"),
        (WRANGLER, "Wrangler X, Sahara"),
        (OUTLANDER, "Outlander SEL y Sport 2023"),
        (TACOMA, "Tacoma TRD Sport y Off Road"),
        (TACOMA, "Tacoma TRD Sport/Off Road"),
        (TACOMA, "Tacoma TRD Off Road o Pro"),
        (TACOMA, "Tacoma SR 5 velocidades"),
        (TACOMA, "Tacoma SR. 5 velocidades"),
        (TACOMA, "Tacoma SR 5-speed 2015"),
    ],
)
def test_no_trim_or_two_is_unknown(model: tuple[int, int], title: str) -> None:
    assert find_trim(*model, title, None) is None


def test_a_version_wins_over_the_trim_it_is_made_from() -> None:
    assert find_trim(*RAV4, "RAV4 XLE", "Toyota RAV4 XLE Premium 2024") == "XLE PREMIUM"
    assert find_trim(*ROGUE, "Rogue SV 2026", "Nissan Rogue Dark Armor") == "DARK ARMOR"
    assert find_trim(*WRANGLER, "Wrangler Sport S 2024", None) == "SPORT S"
    assert find_trim(*RAV4, "Toyota RAV4 Prime 2021", "RAV4 Prime SE 2021") == "PRIME SE"
    assert find_trim(*RAV4, "Toyota RAV4 Prime 2021", "RAV4 Prime XSE 2021") == "PRIME XSE"


@pytest.mark.parametrize(
    ("model", "description", "trim"),
    [
        (RAM, "Ram 1500 Laramie Longhorn 2022", "LONGHORN"),
        (ROGUE, "Nissan Rogue SV Rock Creek 2024", "ROCK CREEK"),
        (OUTLANDER, "Outlander SE Black Edition 2023", "BLACK EDITION"),
        (CHEROKEE, "Grand Cherokee Laredo Altitude 2020", "ALTITUDE"),
        (F150, "F150 STX Lobo", "LOBO"),
        (WRANGLER, "Wrangler Sahara High Altitude", "HIGH ALTITUDE"),
        (WRANGLER, "Wrangler Sport Willys", "WILLYS"),
        (COROLLA, "Tenemos Corolla LE, SE y XSE", None),
        (COROLLA, "Corolla LE / SE 2024", None),
        (COROLLA, "Corolla LE 2018 y SE 2019", None),
        (F150, "F150 XLT, Lariat y Platinum", None),
        (WRANGLER, "Wrangler Sahara o Rubicon", None),
        (TACOMA, "Tacoma TRD Sport y TRD Off Road", None),
        (COROLLA, "Corolla LE, se vende", "LE"),
        (COROLLA, "Corolla LE con aros XSE", "LE"),
        (TACOMA, "Toyota Tacoma SR 5 2015", "SR5"),
        (WRANGLER, "Wrangler Rubicon x viaje", None),
        (F150, "F150 XLT and Lariat", None),
        (F150, "F150 XLT or Lariat", None),
        (F150, "F150 XLT; Lariat; Platinum", None),
        (F150, "F150 XLT + Lariat", None),
        (F150, "F150 XLT\nLariat\nPlatinum", None),
        (F150, "F150 XLT $20,000, Lariat $30,000", None),
        (COROLLA, "Corolla LE. SE. XSE", None),
        (COROLLA, "Corolla LE\nSE\nXSE", None),
        (COROLLA, "Corolla LE and SE", None),
        (CHEROKEE, "Grand Cherokee Limited\nLaredo", None),
        (TACOMA, "Tacoma TRD Sport y Off Road", None),
        (TACOMA, "Tacoma SR 5 velocidades", None),
        (COROLLA, "Corolla XLE 2018. 1.8 L", "XLE"),
        (COROLLA, "Corolla LE. Se vende", "LE"),
        (RAM, "Ram 1500 Laramie, 2500 Rebel", "LARAMIE"),
    ],
)
def test_every_trim_after_the_model_counts_in_a_description(
    model: tuple[int, int], description: str, trim: str | None
) -> None:
    assert find_trim(*model, "Se vende", description) == trim


@pytest.mark.parametrize(
    ("model", "text", "trim"),
    [
        (COROLLA, "Corolla LE y SE disponibles", None),
        (COROLLA, "Corolla LE, SE disponibles", None),
        (COROLLA, "Corolla LE / SE disponibles", None),
        (COROLLA, "Corolla LE o SE desde $15,000", None),
        (COROLLA, "Corolla LE 2018 y SE para la venta", None),
        (COROLLA, "corolla le y se disponibles", None),
        (COROLLA, "Corolla LE SE disponibles", None),
        (ROGUE, "Rogue SV y SL disponibles", None),
        (OUTLANDER, "Outlander SEL y ES disponibles", None),
        (RAV4, "RAV4 XLE y LE usadas", None),
        (WRANGLER, "Wrangler Sahara, X $15,000", None),
        (WRANGLER, "Wrangler Rubicon, Rubicon x partes", None),
        # Still one trim, and then Spanish.
        (COROLLA, "COROLLA LE, SE VENDE", "LE"),
        (COROLLA, "Corolla XLE 2015, le falta el motor", "XLE"),
        (COROLLA, "Corolla LE 2015, le urge", "LE"),
        (OUTLANDER, "Outlander SEL, es nueva", "SEL"),
        (WRANGLER, "Wrangler Sahara 2012 x $15,000", "SAHARA"),
    ],
)
def test_a_short_second_trim_before_any_word_makes_the_ad_unknown(
    model: tuple[int, int], text: str, trim: str | None
) -> None:
    assert find_trim(*model, text, None) == trim
    assert find_trim(*model, "Vendo", text) == trim


def test_an_outlander_sport_is_never_mixed_with_the_bigger_outlander() -> None:
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander SE 2024", None) == "SE"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander Sport 2024 SE", None) == "SPORT SE"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander Sport 2024", None) == "SPORT"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander 2015 SEL (Sport)", None) == "SPORT SEL"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander", "OUTLANDER SPORT 2025") == "SPORT"
    # The title is about one car and the description about another.
    other = "También tenemos Outlander Sport 2023"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander SE 2024", other) is None
    both = "Outlander SE 2024. También tenemos Outlander Sport 2023"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander 2024", both) is None
    bigger = "También tenemos Outlander SEL 2024"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander Sport 2022", bigger) is None
    # A description can say Sport after the trim, like a title.
    after = "Outlander SEL Sport 2023"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander 2023", after) == "SPORT SEL"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander SEL 2023", after) is None
    assert find_trim(*OUTLANDER, "Vendo", "Outlander SE 2021 Sport") == "SPORT SE"
    assert find_trim(*OUTLANDER, "Vendo", "Outlander SE Sport 2021") == "SPORT SE"
    assert find_trim(*OUTLANDER, "Vendo", "Mitsubishi Outlander 2015 SEL (Sport)") == "SPORT SEL"
    assert find_trim(*OUTLANDER, "Vendo", "Outlander SEL y Sport 2023") is None
    # The same car, with its name cut short.
    short = "La Outlander está como nueva"
    assert find_trim(*OUTLANDER, "Mitsubishi Outlander Sport 2022", short) == "SPORT"


@pytest.mark.parametrize(
    ("description", "trim"),
    [
        ("Toyota Corolla SE 2018, un dueño", "SE"),
        ("Corolla 2018 XSE", "XSE"),
        ("Tiene aros XSE y motor nuevo", None),  # A part of another trim.
        ("Se vende. El Corolla se ve nuevo", None),
        ("Tenemos RAV4 XLE y Tacoma SR5", None),
        ("El Corolla se le daño la transmision", None),
        ("Corolla 2016\nS/ 7500", None),
        ("Corolla 2016 S/ 7500", None),
        ("Corolla SE\nUn dueño", "SE"),
        ("Corolla 2018\nLE falta el motor", None),
        (None, None),
    ],
)
def test_the_description_counts_only_right_after_the_model(
    description: str | None, trim: str | None
) -> None:
    assert find_trim(*COROLLA, "Toyota Corolla 2018", description) == trim


def test_a_title_and_a_description_that_disagree_are_unknown() -> None:
    assert find_trim(*COROLLA, "Toyota Corolla LE", "Toyota Corolla SE 2018") is None


def test_the_word_es_does_not_hide_the_real_trim() -> None:
    assert find_trim(*OUTLANDER, "Outlander SE 2019", "La Outlander es automatica") == "SE"


def test_the_next_line_or_the_next_truck_is_not_the_trim() -> None:
    assert find_trim(*OUTLANDER, "Outlander", "Mitsubishi Outlander 2019\nEs 4 cilindros") is None
    assert find_trim(*OUTLANDER, "Outlander", "Mitsubishi Outlander 2019\nES, con piel") is None
    assert find_trim(*WRANGLER, "Wrangler", "Vendo Wrangler 2012 x 15,000") is None
    assert find_trim(*RAM, "Ram 1500 2022", "Tenemos Ram 1500, 2500 Laramie") is None
    assert find_trim(*RAM, "Ram 1500 2022", "Ram 1500 2022 Laramie") == "LARAMIE"


def test_other_models_have_no_trims() -> None:
    assert find_trim(49, 1, "Toyota Camry LE", None) is None


def test_each_trim_has_its_own_count_and_price(tmp_path: Path) -> None:
    corolla = {"make_id": 49, "model_id": 717}
    le = [corolla | {"title": "Corolla LE", "price": 10_000 + 1_000 * n} for n in range(5)]
    se = corolla | {"title": "Corolla SE", "price": 20_000, "year": 2020}
    unknown = [corolla | {"price": 15_000}] * 6
    no_price = corolla | {"title": "Corolla SE", "price": None}
    camry = {"title": "Camry LE"}  # No list for it, so it's not in the counts.
    ads = clean_ads(database(tmp_path, *le, se, *unknown, no_price, camry))
    assert [ad.trim for ad in ads] == ["LE"] * 5 + ["SE"] + [None] * 6 + ["SE", None]
    assert count_trims(ads) == [TrimCount("Toyota", "Corolla", ads=13, known=7, unknown=6)]
    assert trim_prices([ad for ad in ads if ad.model_id == 717]) == [
        TrimPrices("LE", PriceRange(5, 11_000, 12_000, 13_000), 2018),
        TrimPrices("SE", PriceRange(1, None, None, None), 2020),
        TrimPrices(None, PriceRange(6, 15_000, 15_000, 15_000), 2018),
    ]


@pytest.mark.parametrize(
    ("title", "description", "sport"),
    [
        ("Ford Bronco Sport 2021", None, True),
        ("Broncosport Badlands 2022", None, True),
        ("SPORT GRIS", None, True),
        ("2022 Ford Bronco Sunroof", "Ford Bronco Sport 2022 Equipado", True),
        ("Ford Bronco 2023", "Motor 1.5L, 15,365 millas", True),
        ("Ford Bronco Sport 2022", "suspension HOSS 2.0", True),
        ("Ford Bronco 2022", "Motor 2.0L Turbo", True),
        ("Ford Bronco 2023", "Motor 3.0L V6", False),
        ("Ford Bronco Raptor 2023", None, False),
        ("Ford Bronco 4X4 Sasquatch 2026", None, False),
        ("Bronco wild track 2022", None, False),
        ("BRONCO BIG BEND 2024", "Motor 2.3 Litros Ecoboost", False),
        ("SHADOW BLK / 2.7L,V6,4X4 / OUTERBANKS", None, False),
        # Both cars come as a Big Bend, an Outer Banks, or a Badlands.
        ("Ford Bronco Big Bend 2021", None, None),
        ("FORD BRONCO OUTER BANKS 2022", "Ford Bronco Badlands", None),
        ("Ford", None, None),
        # A price or a count is not an engine.
        ("Ford Bronco 2021", "2.7 millones de razones", None),
        # The ad says two things that can't both be true.
        ("Ford Bronco Sport 2021", "Motor 2.7L V6", None),
        ("Ford Bronco Raptor 2023", "Motor 1.5L", None),
        ("Ford Bronco Raptor 2023", "Tambien Bronco Sport 2022", None),
        ("Ford Bronco 2023", "Motores 1.5L y 2.7L", None),
    ],
)
def test_which_bronco_an_ad_sells(title: str, description: str | None, sport: bool | None) -> None:
    assert is_sport(BRONCO, title, description) is sport
