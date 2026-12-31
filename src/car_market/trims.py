"""Find an ad's trim, like LE or Limited, in its title and description. Only the 10 models with the
most ads have a list. No trim, or more than one, is None: never a guess."""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import pairwise

# These are also Spanish words ("se vende", "es del 2019"), sizes, or letters. They count only
# right after the model's name or at the start of a title, and only before something that can follow
# a trim. What follows matters for a longer trim that ends in one too, like RUBICON X. The 5 is for
# SR 5, because of "SR 5 velocidades".
SHORT = {"5", "CE", "ES", "GT", "L", "LE", "LS", "R", "S", "SE", "SL", "SR", "ST", "SV", "X", "XL"}

# What can stand between the model and its trim, besides a number.
BETWEEN = [
    "2WD",
    "4WD",
    "4X2",
    "4X4",
    "AWD",
    "CAB",
    "CABINA",
    "CLASSIC",
    "CREW",
    "DOBLE",
    "FWD",
    "HATCH",
    "HATCHBACK",
    "HB",
    "HIBRIDA",
    "HIBRIDO",
    "HYBRID",
    "NEW",
    "PHEV",
    "SEDAN",
    "TIPO",
    "TYPE",
    "UNLIMITED",
]
# What can stand after a short trim, besides a number, a sign, a longer trim, or the end. An X takes
# only a year, a word from BETWEEN, another trim, or the end, because "x" is also "por".
AFTER = [
    "ACCESS",
    "ANO",
    "AUT",
    "AUTOMATICA",
    "AUTOMATICO",
    "BACK",
    "BLACK",
    "BLANCA",
    "BLANCO",
    "CAJA",
    "CAJON",
    "CLEAN",
    "COLOR",
    "COMO",
    "CON",
    "COYOTE",
    "ECO",
    "EDITION",
    "EN",
    "EXCELENTE",
    "FULL",
    "GRIS",
    "HEV",
    "HYBRIDA",
    "INMACULADA",
    "LONGBED",
    "MIDNIGHT",
    "MILLAJE",
    "MILLAS",
    "MOTOR",
    "NEGRA",
    "NEGRO",
    "NIGHTSHADE",
    "NITIDA",
    "NITIDO",
    "NUEVA",
    "NUEVO",
    "PACKAGE",
    "PANORAMICA",
    "PIEL",
    "PLUS",
    "POCO",
    "PREMIUM",
    "RED",
    "ROJA",
    "ROJO",
    "SOLO",
    "SPORT",
    "STANDARD",
    "STD",
    "SUNROOF",
    "SUPERCAB",
    "TOURING",
    "V6",
]
# Between two trims of a list, besides a sign or a price.
LIST_WORDS = ["AND", "O", "OR", "Y"]
# After another trim, SE and LE are Spanish only before one of these: "LE, se vende". Before any
# other word they may be a second trim. PARA is not here: "SE para piezas" can be a trim.
VERBS = [
    "ACEPTA",
    "ALQUILA",
    "BUSCA",
    "CAMBIA",
    "CAMBIAN",
    "DANO",
    "ENTREGA",
    "FALTA",
    "FALTAN",
    "FUNCIONA",
    "HACE",
    "HIZO",
    "NEGOCIA",
    "OFRECE",
    "PUEDE",
    "REGALA",
    "TRASPASA",
    "VE",
    "VENDE",
    "VENDEN",
    "VENDIO",
]


@dataclass(frozen=True)
class Model:
    names: tuple[str, ...]  # As sellers write it, wrong spellings too.
    trims: tuple[str, ...]
    # Other ways to write a trim.
    also: Mapping[str, str] = field(default_factory=dict[str, str])
    # Short ways that count only after another trim, like "TRD Sport y Off Road".
    also_in_a_list: Mapping[str, str] = field(default_factory=dict[str, str])
    # A version, and the trim it is a version of. With both in an ad, the version is the trim.
    versions: Mapping[str, str] = field(default_factory=dict[str, str])
    other_cars: tuple[str, ...] = ()  # Models that sellers file under this one.
    sport_is_another_car: bool = False
    # Engines that only one of the two cars has. With these, an ad that names neither the Sport nor
    # one of the bigger car's trims or engines is unknown, because sellers often leave Sport out.
    sport_engines: tuple[str, ...] = ()
    bigger_engines: tuple[str, ...] = ()


# By the site's make and model ids.
MODELS = {
    (49, 717): Model(
        ("COROLLA", "CORROLLA"),
        ("L", "LE", "XLE", "S", "SE", "XSE", "FX", "CE", "XRS"),
        other_cars=("COROLLA CROSS", "COROLLA IM", "GR COROLLA", "COROLLA GR"),
    ),
    (18, 982): Model(
        ("F150", "F 150"),
        (
            *("XL", "STX", "XLT", "LARIAT", "KING RANCH", "PLATINUM", "LIMITED", "TREMOR"),
            *("RAPTOR", "RAPTOR R", "LOBO", "HARLEY DAVIDSON"),
        ),
        versions={"RAPTOR R": "RAPTOR", "LOBO": "STX"},
        other_cars=("F250", "F 250", "F350", "F 350"),
    ),
    (49, 713): Model(
        ("TACOMA",),
        (
            *("SR", "SR5", "PRERUNNER", "TRD SPORT", "TRD OFF ROAD", "TRD PRO", "LIMITED"),
            *("TRAILHUNTER", "X RUNNER"),
        ),
        also={
            "TRDSPORT": "TRD SPORT",
            "TRD OFFROAD": "TRD OFF ROAD",
            "PRE RUNNER": "PRERUNNER",
            "SR 5": "SR5",
            "SR . 5": "SR5",
        },
        also_in_a_list={
            "SPORT": "TRD SPORT",
            "OFF ROAD": "TRD OFF ROAD",
            "OFFROAD": "TRD OFF ROAD",
            "PRO": "TRD PRO",
        },
    ),
    (49, 709): Model(
        ("RAV4", "RAV 4"),
        (
            *("L", "LE", "XLE", "XLE PREMIUM", "SE", "XSE", "LIMITED", "ADVENTURE", "SPORT"),
            *("TRD OFF ROAD", "WOODLAND", "PRIME", "PRIME SE", "PRIME XSE"),
        ),
        also={"TRD OFFROAD": "TRD OFF ROAD"},
        versions={"XLE PREMIUM": "XLE", "PRIME SE": "PRIME", "PRIME XSE": "PRIME"},
    ),
    (89, 1860): Model(
        ("1500",),
        (
            *("TRADESMAN", "EXPRESS", "ST", "SLT", "BIG HORN", "WARLOCK", "SPORT"),
            *("REBEL", "LARAMIE", "LONGHORN", "LIMITED", "TUNGSTEN", "RHO", "TRX"),
        ),
        also={
            "BIGHORN": "BIG HORN",
            "LONE STAR": "BIG HORN",
            "LONG HORN": "LONGHORN",
            "LIMITED LONGHORN": "LONGHORN",
        },
        versions={"LONGHORN": "LARAMIE"},
        other_cars=("2500", "3500"),
    ),
    (36, 893): Model(
        ("ROGUE", "ROUGE", "ROUGUE", "ROGU"),
        ("S", "SV", "SL", "PLATINUM", "DARK ARMOR", "ROCK CREEK"),
        versions={"DARK ARMOR": "SV", "ROCK CREEK": "SV"},
        other_cars=("ROGUE SPORT",),
    ),
    (35, 1198): Model(
        ("OUTLANDER",),
        (
            *("ES", "SE", "SEL", "LE", "LS", "XLS", "GT", "BLACK EDITION", "TRAIL EDITION"),
            *("PLATINUM EDITION", "RALLIART"),
        ),
        versions={"BLACK EDITION": "SE"},
        sport_is_another_car=True,
    ),
    (26, 1097): Model(
        ("WRANGLER",),
        (
            *("SE", "X", "SPORT", "SPORT S", "WILLYS", "SAHARA", "RUBICON", "RUBICON X"),
            *("RUBICON 392", "MOAB", "ALTITUDE", "HIGH ALTITUDE"),
        ),
        versions={
            "HIGH ALTITUDE": "SAHARA",
            "SPORT S": "SPORT",
            "WILLYS": "SPORT",
            "RUBICON X": "RUBICON",
            "RUBICON 392": "RUBICON",
        },
    ),
    (26, 1091): Model(
        ("GRAND CHEROKEE", "GRAN CHEROKEE", "GRANDCHEROKEE", "GRAND CHEROKEE L", "GRAN CHEROKEE L"),
        (
            *("LAREDO", "ALTITUDE", "LIMITED", "OVERLAND", "HIGH ALTITUDE", "SUMMIT"),
            *("SUMMIT RESERVE", "TRAILHAWK", "SRT", "TRACKHAWK"),
        ),
        also={"ALTITUD": "ALTITUDE", "SRT8": "SRT"},
        versions={"ALTITUDE": "LAREDO", "SUMMIT RESERVE": "SUMMIT"},
    ),
    (22, 1057): Model(
        ("TUCSON",),
        ("GLS", "SE", "SEL", "VALUE", "SPORT", "NIGHT", "N LINE", "XRT", "LIMITED", "ULTIMATE"),
    ),
}

# Not one of the 10, so its ads get no trim. These are only the trims that the Sport doesn't have.
BRONCO = Model(
    ("BRONCO",),
    ("RAPTOR", "WILDTRAK", "SASQUATCH", "EVERGLADES", "BLACK DIAMOND"),
    also={"WILDTRACK": "WILDTRAK", "WILD TRACK": "WILDTRAK", "WILD TRAK": "WILDTRAK"},
    sport_is_another_car=True,
    sport_engines=("1.5", "2.0"),
    bigger_engines=("2.3", "2.7", "3.0"),
)
# Models whose Sport the site files under the same name.
WITH_ANOTHER_SPORT = {ids: model for ids, model in MODELS.items() if model.sport_is_another_car} | {
    (18, 966): BRONCO
}


def find_trim(make_id: int, model_id: int, title: str, description: str | None) -> str | None:
    """The one trim an ad names, or None."""
    model = MODELS.get((make_id, model_id))
    return None if model is None else read_trim(model, title, description)


def read_trim(model: Model, title: str, description: str | None) -> str | None:
    """The one trim of this list that an ad names, or None."""
    parts = [_words(title), _words(description or "")]
    if any(_places(parts[0], car.split()) for car in model.other_cars):
        return None
    found = _read(model, parts[0])[0] | _long_trims(model, parts[0]) | _read(model, parts[1])[0]
    found -= {base for version, base in model.versions.items() if version in found}
    if len(found) > 1:
        return None
    trim = next(iter(found), None)
    if not model.sport_is_another_car:
        return trim
    sport = is_sport(model, title, description)
    if sport is None:
        return None
    if not sport:
        return trim
    return f"SPORT {trim}" if trim else "SPORT"


def is_sport(model: Model, title: str, description: str | None) -> bool | None:
    """Whether an ad for a model whose Sport is another car is for the Sport. None when it isn't
    clear which one it sells."""
    words = _words(title)
    named = _names_sport(model, words, _words(description or ""))
    if named is None or not model.sport_engines:
        return named
    engines = _engines(words) | _engines(_words(description or ""))
    sport = named or not engines.isdisjoint(model.sport_engines)
    bigger = (
        _read(model, words)[0]
        or _long_trims(model, words)
        or _read(model, _words(description or ""))[0]
        or engines.intersection(model.bigger_engines)
    )
    return None if sport == bool(bigger) else sport


def _names_sport(model: Model, words: list[str], description: list[str]) -> bool | None:
    """Whether the ad names the Sport. None when it names both cars."""
    in_title, title_cars = _read(model, words)
    in_title |= _long_trims(model, words)
    in_description, description_cars = _read(model, description)
    if len(title_cars) > 1:
        return None
    if "SPORT" in words or any(f"{name}SPORT" in words for name in model.names):
        return None if in_description and False in description_cars else True
    if len(description_cars) > 1 or (in_title and True in description_cars):
        return None
    return True in description_cars


def _engines(words: list[str]) -> set[str]:
    """Sizes like 2.7L, 2.3 Litros, or 1.5 EcoBoost."""
    after = {"L", "LITROS", "LITRO", "LITER", "LITERS", "LTS", "ECOBOOST", "TURBO"}
    return {word for word, unit in pairwise(words) if unit in after}


def _words(text: str) -> list[str]:
    """Capital letters and numbers as words, and each sign by itself. No accents, or MÁS would
    leave an S. Dashes go, so OFF-ROAD and OFF ROAD are the same. "es" and "Es" stay as they are,
    because they are the verb and not the trim. A line break is a sign. 4 x 4 is one word, and so
    is 1,8, or they would leave an X and an L. S.E. is SE."""
    text = re.sub(
        r"\b(?:[^\W\d_]\.\s*)+[^\W\d_]\b\.?", lambda word: re.sub(r"\W", "", word[0]) + " ", text
    )
    text = re.sub(r"\b([24])\s*[xX\u00d7]\s*([24])\b", r"\1X\2", text)
    capitals = re.sub(
        r"\w+", lambda word: word[0] if word[0] in {"es", "Es"} else word[0].upper(), text
    )
    plain = unicodedata.normalize("NFKD", capitals)
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return re.findall(r"\d+(?:[.,]\d+)+|[^\W_]+|[^\w\s-]|\n", plain)


def _read(model: Model, words: list[str]) -> tuple[set[str], set[bool]]:
    """The trims right after each mention of the model, and whether each mention is the Sport. A
    description also names parts, like "aros Raptor", and other cars, so no other place counts."""
    found: set[str] = set()
    are_sport: set[bool] = set()
    for end in _model_ends(model, words):
        trims, sport = _read_from(model, words, end)
        found |= trims
        are_sport |= sport
    return found, are_sport


def _long_trims(model: Model, words: list[str]) -> set[str]:
    """A title is about one car, so a long trim counts anywhere in it. A short one can also start
    it, because the site already shows the model."""
    found, _ = _read_from(model, words, 0)
    place = 0
    while place < len(words):
        name = _name_at(model.trims + tuple(model.also), words, place)
        if name is None or name in SHORT:
            place += 1
        else:
            found |= _read_from(model, words, place)[0]
            place += len(name.split())
    return found


def _read_from(model: Model, words: list[str], place: int) -> tuple[set[str], set[bool]]:
    """Every trim from here on, so "LE, SE y XSE" is three. "SEL Sport" is one car, the Sport, but
    "SEL y Sport" is two."""
    names = {trim: trim for trim in model.trims} | dict(model.also)
    found: set[str] = set()
    are_sport: set[bool] = set()
    is_list = False
    while place < len(words):
        word = words[place]
        name = _name_at(names, words, place)
        if name is not None:
            found.add(names[name])
            names |= model.also_in_a_list
            place += len(name.split())
            continue
        doubtful = _longest_name(names, words, place)
        if found and doubtful is not None and names[doubtful] not in found:
            if not _is_spanish(doubtful, words, place):
                found.add(f"{doubtful}?")  # Maybe a second trim, so the ad is unknown.
            break
        if model.sport_is_another_car and word == "SPORT":
            are_sport |= {True, not is_list}
        elif not _can_stand_between(model, word) and not (found and _is_separator(word)):
            break
        is_list = is_list or (bool(found) and _is_separator(word) and word not in {"(", ")"})
        place += 1
    return found, are_sport or {False}


def _name_at(names: Iterable[str], words: list[str], place: int) -> str | None:
    """The longest name here. If that one is doubtful, there is none."""
    name = _longest_name(names, words, place)
    if name is None:
        return None
    last = name.split()[-1]
    if last in SHORT and not _can_end(last, words, place + len(name.split()), names):
        return None
    return name


def _longest_name(names: Iterable[str], words: list[str], place: int) -> str | None:
    """The longest, so TRD SPORT is not SPORT."""
    here = [name for name in names if words[place : place + len(name.split())] == name.split()]
    return max(here, key=lambda name: len(name.split()), default=None)


def _is_spanish(name: str, words: list[str], place: int) -> bool:
    """Whether a doubtful name after another trim is clearly not a trim: "LE, se vende", or
    "Sahara 2012 x $15,000". In "Sahara, X $15,000" it may be one."""
    after = words[place + 1 : place + 2]
    if name in {"LE", "SE"}:
        return after != [] and after[0] in VERBS
    is_price = after != [] and (after[0] == "$" or after[0][0].isdecimal())
    return name == "X" and is_price and not _is_separator(words[place - 1])


def _model_ends(model: Model, words: list[str]) -> set[int]:
    return {
        place + len(name.split()) for name in model.names for place in _places(words, name.split())
    }


def _can_stand_between(model: Model, word: str) -> bool:
    """One digit is an engine size or a count, like 2 L. In "1500, 2500 Laramie" the trim is the
    other truck's."""
    return (
        word in BETWEEN
        or (word.isdecimal() and len(word) > 1 and word not in model.other_cars)
        or word in {"/", "|", ",", "(", ")"}
    )


def _is_separator(word: str) -> bool:
    is_price = re.fullmatch(r"\d{1,3}([.,]\d{3})+|\d+K", word) is not None
    return is_price or word in LIST_WORDS or not word[0].isalnum()


def _can_end(last: str, words: list[str], place: int, trims: Iterable[str]) -> bool:
    """Whether a short word is a trim, and not Spanish, by what comes after it."""
    long_trims = {trim.split()[0] for trim in trims} - SHORT  # "se le dañó" is not two trims.
    if last == "X":
        after = next((word for word in words[place:] if word[0].isalnum() or word == "$"), None)
        has_year = any(_is_year(word) for word in words[:place])  # "2012 x 2000" is a price.
        if after is None or after in {*BETWEEN, *LIST_WORDS, *long_trims}:
            return True
        return _is_year(after) and not has_year
    if place == len(words):
        return True
    word = words[place]
    if last == "S" and word == "/":  # "S/ 7500" and "s/ título" are not trims, but "S / SE" is two.
        return words[place + 1 : place + 2] in [[trim] for trim in trims]
    # In capitals, "ES NUEVA" and "ES 4 CILINDROS" are verbs too.
    if (
        last == "ES"
        and word not in {"CON", *LIST_WORDS}
        and word[0].isalnum()
        and not _is_year(word)
    ):
        return False
    return not word.isalpha() or word in {*BETWEEN, *AFTER, *LIST_WORDS, *long_trims}


def _is_year(word: str) -> bool:
    return re.fullmatch(r"(19|20)\d\d", word) is not None


def _places(words: list[str], name: list[str]) -> list[int]:
    size = len(name)
    return [at for at in range(len(words) - size + 1) if words[at : at + size] == name]
