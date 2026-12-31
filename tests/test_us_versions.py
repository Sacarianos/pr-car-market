import pytest
from us_fakes import local

from car_market.us_versions import LocalCar, local_car

F150 = (18, 982, "Ford", "F-150")
BRONCO = (18, 966, "Ford", "Bronco")
OUTLANDER = (35, 1198, "Mitsubishi", "Outlander")
CIVIC = (21, 1029, "Honda", "Civic")
NINE_11 = (42, 1261, "Porsche", "Porsche 911")
GV70 = (90, 1945, "Genesis", "GV70")
X5 = (7, 1620, "BMW", "BMW X5")
GLC = (33, 1802, "Mercedes Benz", "GLC")
WRANGLER = (26, 1097, "Jeep", "Wrangler")
ELANTRA = (22, 1048, "Hyundai", "Elantra")


def car(title: str, ids: tuple[int, int, str, str], description: str | None = None) -> LocalCar:
    found = local_car(local(title=title, car=ids, description=description))
    assert isinstance(found, LocalCar), found
    return found


@pytest.mark.parametrize(
    ("ids", "title", "model", "version"),
    [
        ((49, 717, "Toyota", "Corolla"), "Toyota Corolla LE 2023", "Corolla", "LE"),
        (F150, "Ford F-150 Lariat", "F-150", "LARIAT"),
        (BRONCO, "Ford Bronco Sport Big Bend", "Bronco Sport", "BIG BEND"),
        (BRONCO, "Ford Bronco Wildtrak", "Bronco", "WILDTRAK"),
        (OUTLANDER, "Mitsubishi Outlander Sport SE", "Outlander Sport", "SE"),
        (OUTLANDER, "Mitsubishi Outlander SEL", "Outlander", "SEL"),
        (CIVIC, "Honda Civic Si 2023", "Civic", "SI"),
        (CIVIC, "Honda Civic Type R", "Civic", "TYPE R"),
        (CIVIC, "Honda Civic LX", "Civic", "LX"),
        (NINE_11, "Porsche 911 Carrera S", "911", "CARRERA S"),
        (NINE_11, "Porsche 911 Carrera", "911", "CARRERA"),
        (NINE_11, "Porsche Carrera 4S 2021", "911", "CARRERA 4S"),
        (NINE_11, "Porsche 911 Turbo S", "911", "TURBO S"),
        (NINE_11, "Porsche 911 GT3 RS", "911", "GT3 RS"),
        (GV70, "Genesis GV70 2.5T Prestige", "GV70", "2.5T"),
        (GV70, "Genesis GV70 3.5 T Sport", "GV70", "3.5T"),
        (X5, "BMW X5 xDrive40i M Package", "X5", "40I"),
        (X5, "BMW X5 XDRIVE 45E", "X5", "45E"),
        (GLC, "Mercedes-Benz GLC300 2022", "GLC", "300"),
        (GLC, "Mercedes-Benz GLC 43 AMG", "GLC", "43"),
        (WRANGLER, "Jeep Wrangler Unlimited Sport S", "Wrangler", "SPORT S"),
        (ELANTRA, "Hyundai Elantra SEL", "Elantra", "SEL"),
    ],
)
def test_the_model_and_version_an_ad_sells(
    ids: tuple[int, int, str, str], title: str, model: str, version: str
) -> None:
    found = car(title, ids)

    assert (found.model, found.version) == (model, version)


@pytest.mark.parametrize(
    ("ids", "title", "description", "reason"),
    [
        (F150, "Ford F-150", None, "version not stated"),
        (F150, "Ford F-150 XL", "Ford F-150 Lariat", "version not stated"),
        (BRONCO, "Ford Bronco 2022", None, "Bronco or Bronco Sport, not clear"),
        (CIVIC, "Honda Civic 2022", "si le interesa, llame", "version not stated"),
        (NINE_11, "Porsche 911 2022", "Twin Turbo", "version not stated"),
        (GV70, "Genesis GV70", None, "version not stated"),
        (WRANGLER, "Jeep Wrangler Sport 2 puertas", None, "2 doors"),
        ((1, 1, "Ford", "Escape"), "Ford Escape SE", None, "no list of versions"),
    ],
)
def test_a_version_that_is_not_clear_is_never_guessed(
    ids: tuple[int, int, str, str], title: str, description: str | None, reason: str
) -> None:
    assert local_car(local(title=title, car=ids, description=description)) == reason


def test_hybrid_diesel_and_drive_come_from_the_text() -> None:
    hybrid = car("Ford F-150 Lariat Hybrid 4x4", F150)
    plain = car("Ford F-150 XL 4x2", F150)

    assert (hybrid.power, hybrid.four_wheel) == ("hybrid", True)
    assert (plain.power, plain.four_wheel) == ("gas", False)
    assert car("Ford F-150 XLT", F150).four_wheel is None


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Honda Civic Si", "Honda Civic Si"),
        ("Honda Civic Type R", "Honda Civic Type R"),
        ("Honda Civic LX", "Honda Civic"),
    ],
)
def test_the_fast_civics_have_their_own_row(title: str, name: str) -> None:
    assert car(title, CIVIC).name == name


@pytest.mark.parametrize(
    ("ids", "title", "description", "reason"),
    [
        (GLC, "Mercedes-Benz GLC 300 Coupe", None, "coupe, not compared"),
        ((33, 1818, "Mercedes Benz", "GLE"), "GLE 53", "AMG GLE 53 Coupé", "coupe, not compared"),
        (
            (26, 1091, "Jeep", "Grand Cherokee"),
            "Jeep Grand Cherokee Limited",
            "JEEP GRAND CHEROKEE L LIMITED, 3 filas",
            "three-row L, not compared",
        ),
        (NINE_11, "Porsche 911 Carrera S", "911 Carrera 4S", "version not stated"),
        (X5, "BMW X5 40i", "BMW X5 M60i", "version not stated"),
    ],
)
def test_another_body_or_two_versions_are_not_compared(
    ids: tuple[int, int, str, str], title: str, description: str | None, reason: str
) -> None:
    assert local_car(local(title=title, car=ids, description=description)) == reason


def test_a_plain_carrera_in_the_text_agrees_with_the_title() -> None:
    assert car("Porsche 911 Carrera S", NINE_11, "Un Carrera espectacular").version == "CARRERA S"


def test_the_litres_of_an_engine_are_not_the_three_row_l() -> None:
    ids = (26, 1091, "Jeep", "Grand Cherokee")

    assert car("Jeep Grand Cherokee Limited 3.6L", ids).version == "LIMITED"


@pytest.mark.parametrize(
    ("title", "power"),
    [
        ("Ford F-150 XLT Híbrido", "hybrid"),
        ("Ford F-150 XLT HÍBRIDA", "hybrid"),
        ("Ford F-150 XLT hibrid", "hybrid"),
        ("Ford F-150 XLT Diésel", "diesel"),
        ("Ford F-150 XLT TurboDiesel", "diesel"),
    ],
)
def test_accents_and_joined_words_name_the_fuel(title: str, power: str) -> None:
    assert car(title, F150).power == power


@pytest.mark.parametrize(
    ("ids", "title", "four_wheel"),
    [
        (X5, "BMW X5 xDrive40i", True),
        (X5, "BMW X5 40i xDrive", True),
        (X5, "BMW X5 sDrive40i", False),
        (GLC, "Mercedes-Benz GLC 300 4MATIC", True),
    ],
)
def test_the_makers_own_words_name_the_drive(
    ids: tuple[int, int, str, str], title: str, four_wheel: bool
) -> None:
    assert car(title, ids).four_wheel is four_wheel


@pytest.mark.parametrize(
    ("ids", "title", "name", "version"),
    [
        ((18, 1473, "Ford", "Raptor"), "Ford Raptor", "Ford F-150", "RAPTOR"),
        ((18, 1473, "Ford", "Raptor"), "Ford F-150 Raptor R", "Ford F-150", "RAPTOR R"),
        ((49, 1964, "Toyota", "Rav4 Hybrid"), "Toyota RAV4 XSE", "Toyota RAV4 Hybrid", "XSE"),
    ],
)
def test_the_sites_own_model_names(
    ids: tuple[int, int, str, str], title: str, name: str, version: str
) -> None:
    found = car(title, ids)

    assert (found.name, found.version) == (name, version)


@pytest.mark.parametrize(
    ("ids", "title", "reason"),
    [
        ((49, 717, "Toyota", "Corolla"), "Toyota Corolla SE Hatchback", "hatchback"),
        (OUTLANDER, "Mitsubishi Outlander y Outlander Sport", None),
        ((49, 709, "Toyota", "Rav4"), "Toyota RAV4 Prime SE", "version not compared"),
        ((18, 1473, "Ford", "Raptor"), "Ford Ranger Raptor", "version not stated"),
    ],
)
def test_other_cars_are_left_out(
    ids: tuple[int, int, str, str], title: str, reason: str | None
) -> None:
    expected = reason or "Outlander or Outlander Sport, not clear"

    assert local_car(local(title=title, car=ids)) == expected
