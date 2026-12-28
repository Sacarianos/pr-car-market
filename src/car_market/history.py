"""What changed since we first saw each ad. Reads the database and never changes it."""

from dataclasses import dataclass
from pathlib import Path

from car_market.clean import HIGHEST_PRICE, LOWEST_PRICE
from car_market.store import StoreError, read_only

# A price that can't be real, like $1, is a change but says nothing about asking more or less.
CHANGES = """
    WITH prices AS (
        SELECT ad_id, count(*) AS times FROM price_history GROUP BY ad_id
    ), first_real AS (
        SELECT ad_id, price, min(seen_at) FROM price_history
        WHERE price BETWEEN :lowest AND :highest GROUP BY ad_id
    )
    SELECT
        count(*) FILTER (WHERE prices.times > 1),
        count(*) FILTER (WHERE ads.price >= :lowest AND ads.price < first_real.price),
        count(*) FILTER (WHERE ads.price <= :highest AND ads.price > first_real.price),
        (SELECT count(*) FROM gone WHERE back_at IS NULL)
    FROM ads LEFT JOIN prices USING (ad_id) LEFT JOIN first_real USING (ad_id)
"""


@dataclass(frozen=True)
class Changes:
    changed_price: int
    ask_less: int
    ask_more: int
    gone: int


def changes(db: Path) -> Changes:
    with read_only(db) as connection:
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'gone'").fetchone():
            raise StoreError("it has no gone ads yet: run car-market load")
        limits = {"lowest": LOWEST_PRICE, "highest": HIGHEST_PRICE}
        return Changes(*connection.execute(CHANGES, limits).fetchone())


def summary(found: Changes) -> str:
    return "\n".join(
        [
            "Since we first saw each ad, of every kind",
            f"{found.changed_price:7}  changed price",
            f"{found.ask_less:7}  ask less now",
            f"{found.ask_more:7}  ask more now",
            f"{found.gone:7}  gone, sold or not",
        ]
    )
