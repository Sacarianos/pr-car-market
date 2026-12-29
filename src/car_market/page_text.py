"""Turn the bytes of a page into text. No network."""

import codecs


def _one_by_one(error: UnicodeError) -> tuple[str, int]:
    if not isinstance(error, UnicodeDecodeError):
        raise error
    # A few footer bytes are not valid windows-1252 either, so a strict decode would reject every
    # page.
    odd = error.object[error.start : error.end]
    return odd.decode("windows-1252", errors="replace"), error.end


codecs.register_error("car_market.windows_1252", _one_by_one)


def page_text(html: bytes) -> str:
    """The site says windows-1252, but most of what sellers type is sent as UTF-8, in the same
    page. Letters that aren't valid UTF-8 are read as windows-1252."""
    return html.decode("utf-8", errors="car_market.windows_1252")
