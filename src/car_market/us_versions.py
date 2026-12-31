"""Which US model and version a local ad sells. The lists are written by hand. An ad that names no
version, or two, has none: never a guess.

The first 10 models use the lists in `trims.py`. The others are only here, so that the price check
in `fair.py` doesn't change."""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from car_market.clean import CleanAd
from car_market.trims import BRONCO, MODELS, Model, is_sport, read_trim

NOT_STATED = "version not stated"
NO_LIST = "no list of versions"
Ids = tuple[int, int]


@dataclass(frozen=True)
class LocalCar:
    name: str  # The model as we show it.
    make: str  # As Auto.dev writes it.
    model: str
    version: str
    us_trims: tuple[str, ...]  # What Auto.dev calls this version.
    power: str  # "gas", "hybrid" or "diesel".
    four_wheel: bool | None  # None when the ad doesn't say.

    @property
    def us_models(self) -> tuple[str, ...]:
        """Auto.dev files some hybrids under their own model name."""
        return (self.model, f"{self.model} Hybrid") if self.model == "RAV4" else (self.model,)


def _list(names: str, trims: str, **also: str) -> Model:
    """Names and trims as sellers write them, with a comma between each two."""
    return Model(
        tuple(names.split(",")),
        tuple(trims.split(",")),
        also={short.replace("_", " "): trim for short, trim in also.items()},
    )


EX_L = {"EXL": "EX L"}
LISTS: dict[Ids, Model] = {
    (22, 1048): _list("ELANTRA", "SE,SEL,LIMITED,N LINE,N", NLINE="N LINE"),
    (21, 1030): _list("CRV,CR V", "LX,EX,EX L,TOURING,SPORT,SPORT L,SPORT TOURING", **EX_L),
    (22, 1889): _list("VENUE", "SE,SEL,LIMITED"),
    (22, 1848): _list("KONA", "SE,SEL,LIMITED,N LINE,XRT", NLINE="N LINE"),
    (49, 1948): _list("COROLLA CROSS,CROSS", "L,LE,XLE,S,SE,XSE"),
    (36, 1859): _list("KICKS", "S,SV,SR"),
    (22, 1046): _list("ACCENT", "SE,SEL,LIMITED"),
    (36, 1486): _list("VERSA", "S,SV,SR"),
    (36, 885): _list("SENTRA", "S,SV,SR"),
    (27, 1106): _list("SOUL", "LX,S,GT LINE,EX", GTLINE="GT LINE"),
    (27, 1912): _list("SELTOS", "LX,S,EX,SX,X LINE", XLINE="X LINE"),
    (21, 1028): _list("ACCORD", "LX,SPORT,EX,EX L,TOURING", **EX_L),
    (21, 1029): _list("CIVIC", "LX,SPORT,EX,EX L,TOURING,SPORT TOURING,TYPE R", **EX_L),
    (35, 1196): _list("MIRAGE G4,MIRAGE,G4", "ES,LE,SE"),
    (22, 1053): _list("SANTA FE", "SE,SEL,XRT,LIMITED,CALLIGRAPHY", CALIGRAPHY="CALLIGRAPHY"),
    (22, 1882): _list("PALISADE", "SE,SEL,XRT,LIMITED,CALLIGRAPHY", CALIGRAPHY="CALLIGRAPHY"),
    (27, 1109): _list("SPORTAGE", "LX,EX,SX,SX PRESTIGE,X LINE,X PRO", XLINE="X LINE"),
    (18, 999): _list("RANGER", "XL,XLT,LARIAT,RAPTOR"),
    (18, 1670): _list("MAVERICK", "XL,XLT,LARIAT,TREMOR"),
    (49, 707): _list("HIGHLANDER", "LE,SE,XLE,XSE,LIMITED,PLATINUM"),
    (49, 705): _list(
        "4RUNNER,4 RUNNER",
        "SR5,TRD SPORT,TRD OFF ROAD,TRD PRO,LIMITED,PLATINUM",
        TRD_OFFROAD="TRD OFF ROAD",
    ),
    (21, 1783): _list("HRV,HR V", "LX,SPORT,EX,EX L", **EX_L),
    (21, 1039): _list("PILOT", "SPORT,EX L,TOURING,TRAILSPORT,ELITE", **EX_L),
    (36, 897): _list("FRONTIER", "S,SV,PRO 4X,PRO X", PRO4X="PRO 4X"),
    (36, 892): _list("PATHFINDER", "S,SV,SL,PLATINUM,ROCK CREEK"),
    (49, 715): _list("CAMRY", "LE,SE,XLE,XSE,TRD"),
    (26, 1090): _list("COMPASS", "SPORT,LATITUDE,LIMITED,TRAILHAWK"),
}
BRONCO_TRIMS = _list(
    "BRONCO",
    "BASE,BIG BEND,BLACK DIAMOND,OUTER BANKS,BADLANDS,WILDTRAK,EVERGLADES,HERITAGE,RAPTOR",
    BIGBEND="BIG BEND",
    OUTERBANKS="OUTER BANKS",
    WILDTRACK="WILDTRAK",
    WILD_TRAK="WILDTRAK",
    WILD_TRACK="WILDTRAK",
)

# Models whose version is a code in the name, like X5 40i. Each pattern's group is the version.
CODES: dict[Ids, str] = {
    (7, 767): r"\b(?:[XS]DRIVE ?)?(30I|M40I|M50)\b|\b(30) XDRIVE\b",
    (7, 1620): r"\b(?:[XS]DRIVE ?)?(35I|40I|40E|45E|50E|M50I|M60I)\b",
    (33, 1802): r"\b(?:GLC ?(?:AMG )?|AMG )(300|350E|43|63)\b",
    (33, 1818): r"\b(?:GLE ?(?:AMG )?|AMG )(350|450E|450|53|63)\b",
    (90, 1945): r"(?<![\d.])(2\.5|3\.5)(?![\d.])",
}
NINE_ELEVEN = (42, 1261)
NINE_ELEVEN_CODE = (
    r"\b(GT[23](?: RS)?|TARGA(?: 4(?: GTS|S)?)?|CARRERA(?: 4 GTS| 4S| 4| GTS| S| T)?|DAKAR)\b"
)
TURBO = r"\b(TURBO(?: S)?)\b"

# The US make and model of each site model. The Sport cars are handled below.
US: dict[Ids, tuple[str, str]] = {
    (49, 717): ("Toyota", "Corolla"),
    (18, 982): ("Ford", "F-150"),
    (49, 713): ("Toyota", "Tacoma"),
    (49, 709): ("Toyota", "RAV4"),
    (49, 1964): ("Toyota", "RAV4"),
    (89, 1860): ("Ram", "1500"),
    (36, 893): ("Nissan", "Rogue"),
    (35, 1198): ("Mitsubishi", "Outlander"),
    (26, 1097): ("Jeep", "Wrangler"),
    (26, 1091): ("Jeep", "Grand Cherokee"),
    (22, 1057): ("Hyundai", "Tucson"),
    (22, 1048): ("Hyundai", "Elantra"),
    (21, 1030): ("Honda", "CR-V"),
    (18, 966): ("Ford", "Bronco"),
    (22, 1889): ("Hyundai", "Venue"),
    (22, 1848): ("Hyundai", "Kona"),
    (49, 1948): ("Toyota", "Corolla Cross"),
    (36, 1859): ("Nissan", "Kicks"),
    (22, 1046): ("Hyundai", "Accent"),
    (36, 1486): ("Nissan", "Versa"),
    (36, 885): ("Nissan", "Sentra"),
    (27, 1106): ("Kia", "Soul"),
    (27, 1912): ("Kia", "Seltos"),
    (21, 1028): ("Honda", "Accord"),
    (21, 1029): ("Honda", "Civic"),
    (35, 1196): ("Mitsubishi", "Mirage"),
    (22, 1053): ("Hyundai", "Santa Fe"),
    (22, 1882): ("Hyundai", "Palisade"),
    (27, 1109): ("Kia", "Sportage"),
    (18, 999): ("Ford", "Ranger"),
    (18, 1670): ("Ford", "Maverick"),
    (18, 1473): ("Ford", "F-150"),  # The site's "Raptor" model.
    (49, 707): ("Toyota", "Highlander"),
    (49, 705): ("Toyota", "4Runner"),
    (21, 1783): ("Honda", "HR-V"),
    (21, 1039): ("Honda", "Pilot"),
    (36, 897): ("Nissan", "Frontier"),
    (36, 892): ("Nissan", "Pathfinder"),
    (49, 715): ("Toyota", "Camry"),
    (26, 1090): ("Jeep", "Compass"),
    (7, 767): ("BMW", "X3"),
    (7, 1620): ("BMW", "X5"),
    (33, 1802): ("Mercedes-Benz", "GLC"),
    (33, 1818): ("Mercedes-Benz", "GLE"),
    (42, 1261): ("Porsche", "911"),
    (90, 1945): ("Genesis", "GV70"),
}
RAPTOR, RAV4_HYBRID = (18, 1473), (49, 1964)

# What Auto.dev calls a version, where it isn't what we call it. It reads any case.
US_TRIMS: Mapping[str, str] = {
    "EX L": "EX-L",
    "X LINE": "X-Line",
    "GT LINE": "GT-Line",
    "SPORT L": "Sport-L",
    "X PRO": "X-Pro,X-Pro Prestige",
    "SX PRESTIGE": "SX-Prestige",
    "PRO 4X": "PRO-4X",
    "PRO X": "PRO-X",
    "TRD OFF ROAD": "TRD Off Road,TRD Off-Road",
}
US_TRIMS_OF: Mapping[str, Mapping[str, str]] = {
    "Wrangler": {
        "SPORT": "Sport,Unlimited Sport,Sport Altitude,Unlimited Sport Altitude",
        "SPORT S": "Sport S,Unlimited Sport S",
        "WILLYS": "Willys,Unlimited Willys",
        "SAHARA": "Sahara,Unlimited Sahara",
        "HIGH ALTITUDE": "High Altitude,Unlimited Sahara Altitude,Unlimited Sahara High Altitude",
        "RUBICON": "Rubicon,Unlimited Rubicon",
        "RUBICON X": "Rubicon X,Unlimited Rubicon X",
        "RUBICON 392": "Rubicon 392,Unlimited Rubicon 392",
    },
    "Grand Cherokee": {"LAREDO": "Laredo,Laredo E,Laredo X", "ALTITUDE": "Altitude,Altitude X"},
    "1500": {"BIG HORN": "Big Horn,Lone Star", "LONGHORN": "Longhorn,Limited Longhorn"},
    "Tucson": {"SEL": "SEL,SEL Convenience,SEL Premium"},
    "Kona": {"SEL": "SEL,SEL Sport,SEL Convenience,SEL Premium"},
    "Elantra": {"SEL": "SEL,SEL Sport,SEL Convenience"},
    "Accord": {"SPORT": "Sport,Sport Special Edition"},
    "Palisade": {"CALLIGRAPHY": "Calligraphy,Calligraphy Night Edition"},
    "RAV4": {"WOODLAND": "Woodland Edition"},
    "F-150": {"HARLEY DAVIDSON": "Harley-Davidson"},
    "X3": {"30I": "sDrive30i,xDrive30i,30 xDrive", "M40I": "M40i", "M50": "M50 xDrive,M50"},
    "X5": {
        "35I": "sDrive35i,xDrive35i",
        "40I": "sDrive40i,xDrive40i",
        "40E": "xDrive40e iPerformance",
        "45E": "xDrive45e",
        "50E": "xDrive50e",
        "M50I": "M50i",
        "M60I": "M60i",
    },
    "GLC": {
        "300": "GLC 300,GLC 300 4MATIC",
        "350E": "GLC 350e 4MATIC",
        "43": "AMG GLC 43",
        "63": "AMG GLC 63,AMG GLC 63 S",
    },
    "GLE": {
        "350": "GLE 350,GLE 350 4MATIC",
        "450": "GLE 450,GLE 450 4MATIC",
        "450E": "GLE 450e",
        "53": "AMG GLE 53",
        "63": "AMG GLE 63,AMG GLE 63 S",
    },
    "GV70": {"3.5T": "3.5T Sport,3.5T Sport Prestige"},
}
NOT_COMPARED = {"PRIME", "PRIME SE", "PRIME XSE"}  # Another US model, the plug-in RAV4.

COUPE = r"\bCOUPE\b"
THREE_ROWS = r"\bCHEROKEE L\b"
TWO_DOORS = r"\b2 ?(?:PUERTAS|DOORS?|DR|PTAS)\b|\bDOS PUERTAS\b"
HYBRID = r"\b(?:HYBRID|HIBRID[OA]?|PHEV|HEV|4XE)\b"
DIESEL = r"\b(?:(?:ECO|TURBO)?DIESEL|TDI|CUMMINS)\b"
# BMW and Mercedes-Benz have their own words, and BMW often joins them to the version.
FOUR_WHEEL = r"\b(?:4X4|4WD|AWD|4MATIC|XDRIVE\w*)\b"
TWO_WHEEL = r"\b(?:4X2|2WD|FWD|RWD|SDRIVE\w*)\b"


def model_name(make_id: int, model_id: int, make: str, model: str) -> str:
    return f"{make} RAV4 Hybrid" if (make_id, model_id) == RAV4_HYBRID else f"{make} {model}"


def us_name(make_id: int, model_id: int) -> str | None:
    """How a model with a list of versions is shown, or None."""
    if (make_id, model_id) not in US:
        return None
    return model_name(make_id, model_id, *US[make_id, model_id])


def local_car(ad: CleanAd) -> LocalCar | str:
    """What an ad sells, or why that isn't clear."""
    ids = ad.make_id, ad.model_id
    if ids not in US:
        return NO_LIST
    make, model = US[ids]
    title, text = _plain(ad.title), _plain(ad.description or "")
    if model in {"Wrangler", "Bronco"} and re.search(TWO_DOORS, f"{title} | {text}"):
        return "2 doors"
    if model in {"GLC", "GLE"} and re.search(COUPE, f"{title} | {text}"):
        return "coupe, not compared"  # Another US model, which asks more.
    if model == "Grand Cherokee" and re.search(THREE_ROWS, f"{title} | {text}"):
        return "three-row L, not compared"
    if model == "Corolla" and re.search(r"\b(?:HB|HATCH|HATCHBACK)\b", title):
        return "hatchback"
    version: str | None
    if ids == (18, 966):
        sport = is_sport(BRONCO, ad.title, ad.description)
        if sport is None:
            return "Bronco or Bronco Sport, not clear"
        model = "Bronco Sport" if sport else "Bronco"
        without_sport = [
            re.sub(r"(?i)(bronco)[\s-]*sport\b", r"\1", words)
            for words in (ad.title, ad.description or "")
        ]
        version = read_trim(BRONCO_TRIMS, *without_sport)
    elif ids == (35, 1198):
        sport = is_sport(MODELS[ids], ad.title, ad.description)
        if sport is None:
            return "Outlander or Outlander Sport, not clear"
        trim = read_trim(MODELS[ids], ad.title, ad.description)
        model = "Outlander Sport" if sport else model
        version = trim.removeprefix("SPORT").strip() or None if trim else None
    elif ids == RAPTOR:
        other = re.search(r"\b(?:RANGER|BRONCO)\b", f"{title} | {text}")
        r = re.search(r"\bRAPTOR R\b", title)
        version = None if other else "RAPTOR R" if r else "RAPTOR"
    elif ids == NINE_ELEVEN:
        version = _nine_eleven(title, text)
    elif ids in CODES:
        version = _code(CODES[ids], title, text)
        if version == "30":
            version = "30I"
        if version and ids == (90, 1945):
            version += "T"
    elif ids == RAV4_HYBRID:
        version = read_trim(MODELS[49, 709], ad.title, ad.description)
    elif ids == (21, 1029) and re.search(r"\bSI\b", title):
        # "si" is also Spanish for "if", so only a title counts.
        version = None if read_trim(LISTS[ids], ad.title, ad.description) else "SI"
    else:
        version = read_trim(MODELS.get(ids) or LISTS[ids], ad.title, ad.description)
    if version is None:
        return NOT_STATED
    if version in NOT_COMPARED:
        return "version not compared"
    if model == "Mirage" and re.search(r"\bG4\b", f"{title} | {text}"):
        model = "Mirage G4"
    names = US_TRIMS_OF.get(model, {}).get(version) or US_TRIMS.get(version, version)
    both = f"{title} | {text}"
    hybrid = ids == RAV4_HYBRID or re.search(HYBRID, both)
    # Civics that are another car to a buyer, with their own prices.
    own_row = {"SI": " Si", "TYPE R": " Type R"}.get(version, "") if model == "Civic" else ""
    return LocalCar(
        name=model_name(ad.make_id, ad.model_id, make, model) + own_row,
        make=make,
        model=model,
        version=version,
        us_trims=tuple(names.split(",")),
        power="hybrid" if hybrid else "diesel" if re.search(DIESEL, both) else "gas",
        four_wheel=_drive(both),
    )


def _plain(text: str) -> str:
    """Capitals, no accents, and dashes and slashes as spaces."""
    plain = unicodedata.normalize("NFKD", text.upper())
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return " ".join(re.sub(r"[-_/]+", " ", plain).split())


def _code(pattern: str, title: str, text: str) -> str | None:
    """The one code the ad names."""

    def codes(words: str) -> set[str]:
        found = {
            next(group for group in match.groups() if group)
            for match in re.finditer(pattern, words)
        }
        return {"30I" if code == "30" else code for code in found}

    return _the_one(codes(title), codes(text))


def _nine_eleven(title: str, text: str) -> str | None:
    """A Turbo counts only in the title or after "911", because many engines are turbos."""

    def codes(words: str, turbo: str) -> set[str]:
        words = re.sub(r"\b4 S\b", "4S", words)
        found = {match[1] for match in re.finditer(NINE_ELEVEN_CODE, words)}
        return found | {match[1] for match in re.finditer(turbo, words)}

    return _the_one(codes(title, TURBO), codes(text, r"\b911 (TURBO(?: S)?)\b"))


def _the_one(title: set[str], text: set[str]) -> str | None:
    """The one version of the title, or of the description when the title names none. A
    description that names another one makes it unclear. A shorter name of the same one, like
    Carrera for Carrera S, does not."""
    if not title:
        return next(iter(text)) if len(text) == 1 else None
    if len(title) > 1:
        return None
    version = next(iter(title))
    return version if all(version.startswith(other) for other in text) else None


def _drive(text: str) -> bool | None:
    four, two = bool(re.search(FOUR_WHEEL, text)), bool(re.search(TWO_WHEEL, text))
    return None if four == two else four
