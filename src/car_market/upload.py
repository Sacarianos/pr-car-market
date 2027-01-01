"""Send the public numbers to the online database, with psql. All of them or none: the website shows
the old numbers until the last of the new ones is in."""

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from car_market.public import COLUMNS, Numbers, PublicDataError, Row, check

ADDRESS_FILE = Path.home() / ".config" / "car-market" / "neon-uploader.url"
MOST_SECONDS = 300
NOT_AN_ADDRESS = "the address of the online database doesn't look like one"
LOWEST_SHARE = 0.9  # Of the ads online now. Ads are never deleted, so fewer means a mistake.

# Tables that others point to. Their rows are changed in place: deleting a model would also delete
# the months that other uploads saved for it.
KEYS = {"regions": "region", "towns": "town", "models": "slug"}
REPLACED = ("market", "model_prices", "versus_us", "model_years")
KEPT = ("region_results",)  # One result a day. A day that is online never changes.

# What the website's database expects. A generated column fills itself, and "only_one" too.
FORMAT = """
    select json_object_agg(table_name, columns) from (
      select table_name, json_agg(column_name order by column_name) as columns
      from information_schema.columns
      where table_schema = 'public' and is_generated = 'NEVER' and column_name <> 'only_one'
      group by table_name
    ) as tables
"""


class UploadError(Exception):
    """The upload didn't finish. The website has all of the old numbers, or all of the new ones when
    the connection was lost at the very end. It is safe to run it again."""


def upload(numbers: Numbers, address: str) -> None:
    check_it_fits(numbers, address)
    run(address, _script(numbers))


def check_it_fits(numbers: Numbers, address: str) -> None:
    """Stop here when the website should keep what it has. Nothing is sent yet."""
    try:
        check(numbers)
    except PublicDataError as error:
        raise UploadError(str(error)) from error
    _check_format(address)
    _check_newer(numbers, address)


def read_address(file: Path) -> str:
    try:
        return file.read_text().strip()
    except OSError as error:
        raise UploadError(f"no address of the online database: can't read {file}") from error


def run(address: str, sql: str) -> str:
    """What psql prints. The password goes in its environment, where a list of programs doesn't
    show it."""
    command = ["psql", "--no-psqlrc", "--no-password", "--quiet", "--tuples-only", "--no-align"]
    command += ["--set=ON_ERROR_STOP=1", "--file=-"]
    try:
        done = subprocess.run(
            command,
            input=sql,
            capture_output=True,
            text=True,
            timeout=MOST_SECONDS,
            env=os.environ | _sign_in(address),
        )
    except FileNotFoundError as error:
        raise UploadError("psql is missing: sudo apt install postgresql-client") from error
    except subprocess.TimeoutExpired:
        # Without the cause: it holds everything we sent.
        raise UploadError(f"no answer in {MOST_SECONDS} seconds") from None
    if done.returncode:
        first = next(iter(done.stderr.strip().splitlines()), f"psql ended with {done.returncode}")
        raise UploadError(first)
    return done.stdout.strip()


def _sign_in(address: str) -> dict[str, str]:
    """The address as the settings that psql reads."""
    try:
        url = urlsplit(address)
        port = url.port or 5432
    except ValueError:
        raise UploadError(NOT_AN_ADDRESS) from None  # Without the cause: it has the password.
    # An "@" after the host is from a password that wasn't written right.
    rest = f"{url.path}{url.query}{url.fragment}"
    if url.scheme not in {"postgres", "postgresql"} or not url.username or "@" in rest:
        raise UploadError(NOT_AN_ADDRESS)
    options = parse_qs(url.query)
    return {
        "PGHOST": options.get("host", [url.hostname or ""])[0],
        "PGPORT": str(port),
        "PGUSER": unquote(url.username),
        "PGPASSWORD": unquote(url.password or ""),
        "PGDATABASE": unquote(url.path[1:]),
        "PGSSLMODE": options.get("sslmode", ["require"])[0],
        # Without it, the password could go to a server that only says it is ours.
        "PGCHANNELBINDING": options.get("channel_binding", ["prefer"])[0],
        "PGCONNECT_TIMEOUT": "30",
    }


def _check_format(address: str) -> None:
    found: dict[str, list[str]] = json.loads(run(address, FORMAT) or "null") or {}
    for table, columns in COLUMNS.items():
        if different := set(columns) ^ set(found.get(table, ())):
            raise UploadError(
                f"the website's {table} table changed ({', '.join(sorted(different))}): "
                "update public.py and tests/website to match it"
            )


def _check_newer(numbers: Numbers, address: str) -> None:
    online = run(address, "select ads, ads_on from market")
    if not online:
        return
    ads, day = online.split("|")
    (ours,) = numbers.tables["market"]
    if ours["ads_on"] < day:
        raise UploadError(f"the website has newer numbers, from {day}")
    if ours["ads"] < LOWEST_SHARE * int(ads):
        raise UploadError(f"only {ours['ads']:,} ads, and the website has {int(ads):,}")


def _script(numbers: Numbers) -> str:
    """Rows go as JSON, so a value can never be read as a command. The website sees nothing before
    the commit, and a script that was cut has none."""
    parents = list(KEYS)
    steps = ["begin;", *(f"delete from {table};" for table in REPLACED)]
    for table in parents:
        key, *others = (KEYS[table], *(name for name in COLUMNS[table] if name != KEYS[table]))
        change = ", ".join(f"{name} = excluded.{name}" for name in others)
        steps.append(
            _insert(table, numbers.tables[table])
            + f" on conflict ({key}) do "
            + (f"update set {change};" if change else "nothing;")
        )
    for table in reversed(parents):
        kept = _rows(table, numbers.tables[table])
        steps.append(
            f"delete from {table} where {KEYS[table]} not in (select {KEYS[table]} from {kept});"
        )
    steps += [_insert(table, numbers.tables[table]) + ";" for table in reversed(REPLACED)]
    steps += [_insert(table, numbers.tables[table]) + " on conflict do nothing;" for table in KEPT]
    steps.append("commit;")
    return "\n".join(steps)


def _insert(table: str, rows: list[Row]) -> str:
    columns = ", ".join(COLUMNS[table])
    return f"insert into {table} ({columns}) select {columns} from {_rows(table, rows)}"


def _rows(table: str, rows: list[Row]) -> str:
    text = json.dumps(rows, ensure_ascii=False).replace("'", "''")
    return f"json_populate_recordset(null::{table}, '{text}') as {table}_rows"
