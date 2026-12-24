"""Load pages in a normal, visible browser window. Nothing about it is disguised."""

from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress

from playwright.sync_api import Error, Route, sync_playwright

from car_market.crawl import Page

TIMEOUT_MS = 30_000


@contextmanager
def open_browser(*, headless: bool = False) -> Generator[Callable[[str], Page | None]]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        try:
            context = browser.new_context(service_workers="block", java_script_enabled=False)
            tab = context.new_page()
            asked = False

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

            tab.route("**/*", only_the_page)

            def fetch(url: str) -> Page | None:
                nonlocal asked
                asked = True
                try:
                    # Waiting for the whole document puts the body under the timeout too.
                    response = tab.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                    page = Page(response.status, response.body()) if response else None
                except Error:
                    if tab.is_closed():
                        raise  # The window was closed. Stop instead of retrying.
                    return None
                # Leave the page, or a refresh it still has pending can fail the next load. We
                # already have the answer, so a problem here must not turn a 403 into a retry.
                with suppress(Error):
                    tab.goto("about:blank")
                return page

            yield fetch
        finally:
            browser.close()
