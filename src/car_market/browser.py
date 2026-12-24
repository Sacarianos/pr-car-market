"""Load pages in a normal, visible browser window. Nothing about it is disguised."""

from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager, suppress
from typing import Any, Protocol, cast

from playwright.sync_api import Error, Route, sync_playwright
from playwright.sync_api import Page as Tab

from car_market.crawl import REDIRECTS, Page

TIMEOUT_MS = 30_000


class Chromium(Protocol):
    """The two calls used here. Playwright's own types leave their contents unknown."""

    def send(self, method: str, params: dict[str, Any]) -> object: ...
    def on(self, event: str, f: Callable[[dict[str, Any]], None]) -> None: ...


@contextmanager
def open_browser(
    *, headless: bool = False, args: Sequence[str] = ()
) -> Generator[Callable[[str], Page | None]]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless, args=args)
        try:
            context = browser.new_context(service_workers="block", java_script_enabled=False)
            tab = context.new_page()
            asked = False
            status: int | None = None

            def only_the_page(route: Route) -> None:
                """Let through the one page `fetch` asked for: no photos, and nothing the page
                tries to open by itself, which would skip the delay and hide a 403."""
                nonlocal asked
                request = route.request
                main_page = request.is_navigation_request() and request.frame == tab.main_frame
                if asked and main_page:
                    asked = False
                    route.continue_()
                else:
                    route.abort("aborted")

            def on_headers(event: dict[str, Any]) -> None:
                """Note the status before the body arrives, and never follow a redirect.
                Playwright doesn't show redirects to `only_the_page`, so this asks Chromium."""
                nonlocal status
                # A failed or blocked request has no status, and must not erase the one we have.
                status = event.get("responseStatusCode", status)
                request = {"requestId": event["requestId"]}
                with suppress(Error):  # The page can be gone already, after a timeout.
                    if status in REDIRECTS:
                        chromium.send("Fetch.failRequest", request | {"errorReason": "Aborted"})
                    else:
                        chromium.send("Fetch.continueRequest", request)

            tab.route("**/*", only_the_page)
            chromium = cast(Chromium, context.new_cdp_session(tab))
            chromium.on("Fetch.requestPaused", on_headers)
            documents = {"resourceType": "Document", "requestStage": "Response"}
            chromium.send("Fetch.enable", {"patterns": [documents]})

            def fetch(url: str) -> Page | None:
                nonlocal asked, status
                asked, status = True, None
                try:
                    # Waiting for the whole document puts the body under the timeout too.
                    response = tab.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                    page = Page(response.status, response.body()) if response else None
                except Error:
                    if tab.is_closed():
                        raise  # The window was closed. Stop instead of retrying.
                    # Half a 200 is a timeout. Any other status is an answer without its body.
                    page = Page(status, b"") if status is not None and status != 200 else None
                _leave(tab)
                return page

            yield fetch
        finally:
            browser.close()


def _leave(tab: Tab) -> None:
    """Go to a blank page. A pending refresh, or the browser's own error page after a dropped
    connection, would otherwise interrupt the next load. The caller already has its answer, so
    a problem here is never raised."""
    for _ in range(5):
        with suppress(Error):
            tab.goto("about:blank")
            return
        with suppress(Error):
            tab.wait_for_timeout(200)
