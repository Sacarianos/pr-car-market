"""Load pages in a normal, visible browser window. Nothing about it is disguised."""

from collections.abc import Callable, Generator
from contextlib import contextmanager

from playwright.sync_api import Error, Route, sync_playwright

from car_market.crawl import Page

TIMEOUT_MS = 30_000


@contextmanager
def open_browser() -> Generator[Callable[[str], Page | None]]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            tab = browser.new_context(service_workers="block").new_page()

            def only_the_page(route: Route) -> None:
                """Skip photos, ads, and scripts, so each ad costs the site one request."""
                request = route.request
                if request.is_navigation_request() and request.frame == tab.main_frame:
                    route.continue_()
                else:
                    route.abort()

            tab.route("**/*", only_the_page)

            def fetch(url: str) -> Page | None:
                try:
                    response = tab.goto(url, wait_until="commit", timeout=TIMEOUT_MS)
                    return Page(response.status, response.body()) if response else None
                except Error:
                    if tab.is_closed():
                        raise  # The window was closed. Stop instead of retrying.
                    return None

            yield fetch
        finally:
            browser.close()
