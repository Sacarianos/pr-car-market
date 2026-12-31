# Puerto Rico car market

[![CI](https://github.com/Sacarianos/pr-car-market/actions/workflows/ci.yml/badge.svg)](https://github.com/Sacarianos/pr-car-market/actions/workflows/ci.yml)

**What do used cars really ask for in Puerto Rico?** This project reads thousands of local car ads
from [ClasificadosOnline](https://www.clasificadosonline.com), works out a fair asking price for a
model, year and mileage, and compares it with what the same car asks in the United States.

It is a personal project. The website it will feed is
[pr-car-market.vercel.app](https://pr-car-market.vercel.app), which is **still being built** and
shows no prices yet ([its code](https://github.com/Sacarianos/pr-car-market-web)).

[What it found](#what-it-found) ·
[How it works](#how-it-works) ·
[Limits](#the-honest-limits) ·
[Manners and privacy](#how-it-treats-the-ads-site) ·
[Run it](#run-it) ·
[Code map](#map-of-the-code)

## What it found

Worked out on December 31, 2026, from ads saved between December 24 and 30. Every price here is an
**asking price**. Nobody sees what a car sold for.

### In Puerto Rico

- **17,868 ads saved, 17,275 counted.** The rest are repeats, or not cars.
- **Dealers cost more mostly because their cars are newer.** The middle used car asks $28,995 at a
  dealer and $12,000 from a private seller. But the middle dealer car is a 2023, and the middle
  private one is a 2016. For the same model and year, with at least 5 ads on each side, dealers ask
  only about 2% more.
- **One used car ad in five doesn't give its miles.** They are blank or zero in 3,021 of 15,038.
- **The Toyota Corolla is everywhere.** It has 739 ads, more than any other model.

### Against the United States

The same version, year and miles, at dealers on both sides. Of the 48 models with enough ads to
compare, 43 ask more here, one asks the same, and four ask less. The middle model asks 10% more.
Tax and shipping are not included.

Many ads don't say if a truck or SUV has 4WD, and that moves some gaps. The F-150 is somewhere from
10% to 16% more, and the Tacoma from 6% less to 4% more.

| Used model | Ads here | Asks here |
|---|--:|--:|
| Honda Civic Si | 12 | **27%&nbsp;more** |
| Jeep Wrangler | 68 | **16%&nbsp;more** |
| Ram 1500 | 125 | **15%&nbsp;more** |
| Toyota Corolla | 152 | **13%&nbsp;more** |
| Ford F-150 | 160 | **10%&nbsp;more** |
| Toyota RAV4 | 151 | **6%&nbsp;more** |
| Toyota Tacoma | 104 | **3%&nbsp;less** |
| Ford Bronco Sport | 33 | **5%&nbsp;less** |

<a href="https://auto.dev"><picture><source srcset="https://auto.dev/badge/powered-by-dark.svg" media="(prefers-color-scheme: dark)"><img src="https://auto.dev/badge/powered-by-light.svg" alt="Powered by Auto.dev" height="20"></picture></a>

## How it works

### From an ad to a price

```mermaid
---
config:
  flowchart:
    wrappingWidth: 260
    padding: 10
    nodeSpacing: 24
    rankSpacing: 32
    diagramPadding: 24
---
flowchart TD
  accTitle: From an ad to a price
  accDescr: Ads are saved, read into a database and cleaned. Then they give a fair price, and with US ads, a comparison. The website comes later.
  site(["Car ads on<br>ClasificadosOnline"]) --> pages["Save each page"]
  pages --> db[("Database with<br>price history")]
  db --> clean["Set aside repeats<br>and odd values"]
  clean --> fair["Fair price"]
  clean --> gap["Gap with the US"]
  us(["US dealer ads<br>from Auto.dev"]) --> ussaved["Save each answer,<br>once a month"]
  ussaved --> gap
  fair -.-> web(["Website,<br>being built"])
  gap -.-> web
  classDef good fill:#d3f0dc,stroke:#2d8a4e,color:#10351d
  class fair,gap good
```

Everything between the ads and the website happens on one laptop. The saved pages are kept, so the
database can be rebuilt at any time without visiting the site again. It is all plain code. No AI
reads the ads or guesses a price.

### One automatic update

A Windows task starts it at 7 PM, three days after the last one that finished.

```mermaid
---
config:
  flowchart:
    wrappingWidth: 260
    padding: 10
    nodeSpacing: 24
    rankSpacing: 32
    diagramPadding: 24
---
flowchart TD
  accTitle: One automatic update
  accDescr: At 7 PM, three days after the last update, it looks for new ads. If that went well it rechecks the older ones. If anything looks like a block, it stops until the next 7 PM.
  start(["7 PM, 3 days after<br>the last update"]) --> new["Look for new ads,<br>one page at a time"]
  new --> ok{{"Any problem?"}}
  ok -->|no| search["Read the search results<br>of every make"]
  ok -->|yes| stop(["Stop until<br>the next 7 PM"])
  search --> open["Open ads with a new price,<br>ads no longer listed,<br>and older ones we missed"]
  open --> odd{{"Looks blocked?"}}
  odd -->|yes| stop
  odd -->|no| tell["Say how many<br>ads it found"]
  tell --> done(["Finished.<br>Wait 3 days"])
  classDef good fill:#d3f0dc,stroke:#2d8a4e,color:#10351d
  classDef bad fill:#fbdcd8,stroke:#c0392b,color:#4a120b
  class done good
  class stop bad
```

It can stop at any request, not only at the end of a step. What it saved until then is kept, and a
Windows notification says why it stopped.

| It stops when | How soon |
|---|---|
| The site refuses a page, or gives any answer it doesn't expect | At once |
| Pages time out, or the site says it's busy or has an error | After 5 in a row, waiting longer each time |
| Search results can't be read | After 5 in a row |
| New ad numbers show no ad, which is also how a day's new ads normally end | After 100 in a row. It reports a possible block if over 10 of those pages look odd |
| Rechecked pages show neither an ad nor "no longer available" | After 10 in a row |
| Most prices of a make look different, and opening 5 of those ads doesn't confirm it | At once |
| Searches for different years show the same ads | At once |
| It has read 3,000 pages of search results | At once |

An ad is marked as gone only when its own page says so. A block or a timeout never counts as gone,
and gone doesn't mean sold.

### A fair price

```mermaid
---
config:
  flowchart:
    wrappingWidth: 260
    padding: 10
    nodeSpacing: 24
    rankSpacing: 32
    diagramPadding: 24
---
flowchart TD
  accTitle: How a fair price is worked out
  accDescr: Take used ads of the same model up to a year apart. Use only the same trim when enough ads have it. With under 8 ads, or none that reach the year and miles, give no price. Otherwise adjust each price and show the middle.
  car(["Your car: model,<br>year, miles, trim"]) --> ads["Used ads of that model,<br>up to 1 year older or newer"]
  ads --> trim{{"Enough ads<br>of its trim?"}}
  trim -->|yes| only["Use only<br>that trim"]
  trim -->|no| enough{{"Enough ads<br>of every trim?"}}
  enough -->|yes| adjust
  enough -->|no| none(["No price"])
  only --> adjust["Adjust each price to<br>your car's year and miles"]
  adjust --> price(["Middle price, and the<br>range of the middle half"])
  classDef good fill:#d3f0dc,stroke:#2d8a4e,color:#10351d
  classDef bad fill:#fbdcd8,stroke:#c0392b,color:#4a120b
  class price good
  class none bad
```

"Enough" means at least 8 ads, and that they reach your car's year and miles. It says so when it had
to use every trim, and why when there is no price. How much a year or a mile is worth comes from
those same ads. The answer shows dealers, private sellers, and both together.

<details>
<summary><b>An example with a made-up car</b></summary>

<br>

The Coquí GT doesn't exist, and neither do these ads. Say you're looking at a 2021 with 50,000
miles:

| Year | Miles | Asks | As a 2021 with 50,000 miles |
|---|--:|--:|--:|
| 2020 | 72,000 | $17,900 | $20,805 |
| 2020 | 58,000 | $18,500 | $20,351 |
| 2020 | 41,000 | $19,900 | $20,476 |
| 2021 | 66,000 | $18,900 | $20,127 |
| 2021 | 52,000 | $20,900 | $21,065 |
| 2021 | 35,000 | $21,500 | $20,269 |
| 2022 | 48,000 | $21,900 | $20,383 |
| 2022 | 30,000 | $23,900 | $20,725 |

The middle is **$20,430**, and the middle half goes from $20,330 to $20,745. Real ads are much
further apart than these.

</details>

To test it, the code hid 5,000 saved ads one at a time and guessed each price from the others. The
middle price missed by about 10%.

### The comparison with the US

```mermaid
---
config:
  flowchart:
    wrappingWidth: 260
    padding: 10
    nodeSpacing: 24
    rankSpacing: 32
    diagramPadding: 24
---
flowchart TD
  accTitle: How the comparison with the US works
  accDescr: Each used dealer ad here is matched with at least 8 US dealer ads of the same version. The US prices are adjusted to its year and miles. The model's gap is the middle of the gaps of its cars, from 8 cars up.
  ad(["Used car<br>at a dealer"]) --> version{{"Clear version?"}}
  version -->|yes| us{{"8 US ads like it?"}}
  version -->|no| out(["Left out"])
  us -->|yes| adjust["Adjust the US prices to<br>this car's year and miles"]
  us -->|no| out
  adjust --> one["This car's gap: its price<br>against the US middle"]
  one --> many{{"8 cars of the model?"}}
  many -->|no| out
  many -->|yes| middle["Take the middle<br>of its cars' gaps"]
  middle --> gap(["The model's gap"])
  classDef good fill:#d3f0dc,stroke:#2d8a4e,color:#10351d
  classDef bad fill:#fbdcd8,stroke:#c0392b,color:#4a120b
  class gap good
  class out bad
```

It takes local ads from 2015 on, and lists the main models it left out, with the reason. "Like it"
means the same version, up to a year older or newer, with US ads that reach the car's year and
miles. Hybrids, diesels and gas cars are kept apart, except when the US has that version only as a
hybrid.

With a made-up car: it asks $20,000 here and similar US ads come to $16,000, so its gap is 25% more.

## The honest limits

- **Asking prices, not sale prices.** People bargain, and no ad says what was paid.
- **Sometimes there is no price.** Under 8 similar ads, or a year or mileage outside what those ads
  cover, it says so and shows no number.
- **It believes the ad.** A price or mileage that looks wrong is set aside. It is never corrected by
  guessing.
- **Many ads don't name a version.** In the US comparison, ads that name none, or two, are left
  out. Those may be cheaper cars.
- **Some things are not matched.** Color, accidents, title history, packages and, in pickups, cab
  and bed size can all change a price.
- **The history is short.** The first ads were saved on December 24, 2026, so it can't show trends
  yet.

What it left out, on December 31, 2026:

| Ads | Why | Left out of |
|--:|---|---|
| 297 | Not a car, like a trailer or a big truck | Everything |
| 292 | Another ad for the same car | Everything |
| 4 | A type of vehicle it doesn't know | Everything |
| 1,236 | No price | Prices |
| 157 | Price looks wrong, like a monthly payment | Prices |
| 3,032 | No miles, and not marked new | Anything that uses miles |
| 508 | Too few or too many miles for its age | Anything that uses miles |

A price looks wrong under $500, over $1,000,000, or when it is under a third or over four times the
middle price of similar cars.

## How it treats the ads site

- **Slow.** One page at a time, with 2 seconds between pages.
- **Light.** It loads the page and nothing else. No photos, no scripts.
- **In the open.** The site turns away hidden browsers and command line tools, so this opens a normal
  window that you can see. It doesn't pretend to be anything else.
- **It stops when told no.** One refused page ends the run, and it doesn't try again until the next 7
  PM.
- **Not for business.** The site's automatic reply, in December 2026, allowed collecting the data
  for non-commercial use only.

**What stays private.** Saved ads, seller names, phones and the answers from Auto.dev live in a
`data/` folder on one laptop, and Git ignores it. Seller names and phones never leave it.

## Run it

You need [uv](https://docs.astral.sh/uv/), `git`, `gh`, `jq`, `make` and
[gitleaks](https://github.com/gitleaks/gitleaks).

```bash
uv sync
uvx pre-commit install
make check
```

The repo has no ads in it, so the reports need data you collect yourself. Put `uv run car-market`
before each of these, like `uv run car-market report`:

| Command | What it does |
|---|---|
| `scrape --start ID --live` | Saves the first ads, 20 from that ad number on, or as many as `--count` says |
| `daily --live` | Saves the new ads since the last run |
| `recheck --live` | Looks for new prices and removed ads |
| `update --live` | Runs both, one after the other |
| `load` | Puts the saved pages in `data/market.db` |
| `report` | Shows how many ads count, and why not all |
| `us-prices --live` | Saves this month's US ads from Auto.dev |
| `us-gap` | Compares asking prices here with the US |

Without `--live`, nothing touches the ads site or Auto.dev.

`make notebook` opens tables, charts, and the fair price of a car you choose, in the browser.

<details>
<summary><b>More about collecting ads</b></summary>

- Only one run can go at a time. A second one says so and stops.
- `recheck` also saves up to 2,000 older ads a run (`--old-ads`), and opens 3,000 ads at most.
- If the daily run has a problem, `update` leaves the site alone and skips the recheck.
- If the daily run stops at the same ad every day, pass that ad with `--start` and the id after it.
- `make schedule` adds a Windows task that runs the update by itself, about twice a week: at 7 PM, 3
  days after the last one. If the laptop was off then, it runs when you sign in again, and on
  battery it waits until you plug it in.
- A browser window opens while it works, so don't close it. A notification says when it is done or
  why it stopped, and the log is `data/update.log`.

</details>

<details>
<summary><b>More about the notebook and the US prices</b></summary>

- `make notebook` saves the notebook without its results. If another editor saves them, `make check`
  fails, because this repo is public.
- `us-prices` needs a free Auto.dev key in `~/.config/car-market/auto-dev.key`, and makes about 480
  of its 1,000 calls a month. Without `--live` it only says how many calls it would make.
- Its answers are saved, so a second run asks for nothing it already has. It stops before the last
  50 calls.

</details>

## How it is tested

`make check` runs everything, and GitHub runs the same command on every change: over 700 tests,
strict types, code style, a search for leaked passwords, and a check for known security problems in
the packages it uses.

The tests never leave the computer. The ones that need a browser open a small local site that times
out, redirects and refuses on purpose. Each real bug gets one line in
[docs/past-bugs.md](docs/past-bugs.md), with the rule that prevents it.

## Map of the code

Everything is in `src/car_market/`.

| Step | Files |
|---|---|
| Open pages, and know when to stop | `browser.py`, `crawl.py` |
| Find new ads, then recheck old ones | `daily.py`, `recheck.py` |
| Read an ad page or a results page | `ad_page.py`, `search_page.py`, `page_text.py` |
| Keep ads and their price history | `store.py`, `history.py` |
| Decide which ads count | `clean.py` |
| Find the trim, like LE or Limited | `trims.py` |
| Counts, middle prices, fair price | `market.py`, `fair.py` |
| Compare with the US | `us_download.py`, `us_versions.py`, `us_gap.py` |
| The commands | `cli.py` |

- [docs/spec.md](docs/spec.md) has every rule in detail, and why.
- [notebooks/market.ipynb](notebooks/market.ipynb) has the tables and charts.
- [docs/maintaining.md](docs/maintaining.md) covers protecting `main` and setting up AI agents.
- [AGENTS.md](AGENTS.md) has the rules AI agents follow here.
