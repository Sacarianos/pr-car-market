"""Find an ad's trim, like LE or Limited, in its title and description. Only the 10 models with the
most ads have a list. No trim, or more than one, is None: never a guess."""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

# These are also Spanish words ("se vende", "es del 2019"), sizes, or letters. They count only
# right after the model's name, and only before something that can follow a trim. A longer trim that
# ends in one, like RUBICON X, needs that too.
SHORT = {"CE", "ES", "GT", "L", "LE", "LS", "R", "S", "SE", "SL", "SR", "ST", "SV", "X", "XL"}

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
# only a year, a word from BETWEEN, or the end, because "x" is also "por".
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
    "O",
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
    "STANDARD",
    "STD",
    "SUNROOF",
    "SUPERCAB",
    "TOURING",
    "V6",
    "Y",
]


@dataclass(frozen=True)
class Model:
    names: tuple[str, ...]  # As sellers write it, wrong spellings too.
    trims: tuple[str, ...]
    # Other ways to write a trim.
    also: Mapping[str, str] = field(default_factory=dict[str, str])
    # A version, and the trim it is a version of. With both in an ad, the version is the trim.
    versions: Mapping[str, str] = field(default_factory=dict[str, str])
    other_cars: tuple[str, ...] = ()  # Models that sellers file under this one.
    sport_is_another_car: bool = False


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


def find_trim(make_id: int, model_id: int, title: str, description: str | None) -> str | None:
    """The one trim an ad names, or None."""
    model = MODELS.get((make_id, model_id))
    if model is None:
        return None
    parts = [_words(title), _words(description or "")]
    if any(_places(parts[0], car.split()) for car in model.other_cars):
        return None
    in_title = _trims(model, parts[0], is_title=True)
    in_description = _trims(model, parts[1], is_title=False)
    found = in_title | in_description
    found -= {base for version, base in model.versions.items() if version in found}
    if len(found) > 1:
        return None
    trim = next(iter(found), None)
    if not model.sport_is_another_car:
        return trim
    title_cars, description_cars = (_are_sport(model, words) for words in parts)
    if len(title_cars) > 1:
        return None
    if "SPORT" in parts[0]:
        if in_description and False in description_cars:
            return None
    elif len(description_cars) > 1 or (in_title and True in description_cars):
        return None
    elif True not in description_cars:
        return trim
    return f"SPORT {trim}" if trim else "SPORT"


def _are_sport(model: Model, words: list[str]) -> set[bool]:
    """Whether each mention of the model is the Sport. Both answers mean two cars."""
    return {
        any(words[at : at + 1] == ["SPORT"] for at in _starts_from(model, words, end))
        for end in _model_ends(model, words)
    }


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


def _trims(model: Model, words: list[str], *, is_title: bool) -> set[str]:
    """A description also names parts, like "aros Raptor", and other cars. So a trim counts there
    only right after the model's name, or after another trim that does: "LE, SE y XSE" is three.
    In a title, only a short one has to."""
    names = {trim: trim for trim in model.trims} | dict(model.also)
    longest_first = sorted(names, key=lambda name: -len(name.split()))  # TRD SPORT is not SPORT.
    starts = _after_model(model, words, is_title=is_title)
    found: set[str] = set()
    place = 0
    while place < len(words):
        fits = (
            name
            for name in longest_first
            if words[place : place + len(name.split())] == name.split()
            and (place in starts or (is_title and name not in SHORT))
        )
        name = next(fits, None)
        if name is None:
            place += 1
            continue
        place += len(name.split())
        last = name.split()[-1]
        if last not in SHORT or _can_end(last, words, place, names):
            found.add(names[name])
            starts.update(_starts_from(model, words, place))
    return found


def _after_model(model: Model, words: list[str], *, is_title: bool) -> set[int]:
    """Every place where a trim could stand: right after the model, or after a year and such.
    A title can start with the trim, because the site already shows the model."""
    ends = _model_ends(model, words) | ({0} if is_title else set[int]())
    return {start for end in ends for start in _starts_from(model, words, end)}


def _model_ends(model: Model, words: list[str]) -> set[int]:
    return {
        place + len(name.split()) for name in model.names for place in _places(words, name.split())
    }


def _starts_from(model: Model, words: list[str], place: int) -> list[int]:
    starts = [place]
    while place < len(words) and _can_stand_between(model, words[place]):
        place += 1
        starts.append(place)
    return starts


def _can_stand_between(model: Model, word: str) -> bool:
    """One digit is an engine size or a count, like 2 L. In "1500, 2500 Laramie" the trim is the
    other truck's."""
    return (
        word in BETWEEN
        or (word.isdecimal() and len(word) > 1 and word not in model.other_cars)
        or word in {"/", "|", ",", "&", "(", ")", "Y", "O"}
        or (model.sport_is_another_car and word == "SPORT")
    )


def _can_end(last: str, words: list[str], place: int, trims: Iterable[str]) -> bool:
    """Whether a short word is a trim, and not Spanish, by what comes after it."""
    if last == "X":
        after = next((word for word in words[place:] if word[0].isalnum() or word == "$"), None)
        has_year = any(_is_year(word) for word in words[:place])  # "2012 x 2000" is a price.
        return after is None or after in BETWEEN or (_is_year(after) and not has_year)
    if place == len(words):
        return True
    word = words[place]
    long_trims = {trim.split()[0] for trim in trims} - SHORT  # "se le dañó" is not two trims.
    if last == "S" and word == "/":  # "S/ 7500" and "s/ título" are not trims, but "S / SE" is two.
        return words[place + 1 : place + 2] in [[trim] for trim in trims]
    # In capitals, "ES NUEVA" and "ES 4 CILINDROS" are verbs too.
    if last == "ES" and word not in {"CON", "O", "Y"} and word[0].isalnum() and not _is_year(word):
        return False
    return not word.isalpha() or word in {*BETWEEN, *AFTER} or word in long_trims


def _is_year(word: str) -> bool:
    return re.fullmatch(r"(19|20)\d\d", word) is not None


def _places(words: list[str], name: list[str]) -> list[int]:
    size = len(name)
    return [at for at in range(len(words) - size + 1) if words[at : at + size] == name]
