# Puerto Rico car market

[![CI](https://github.com/Sacarianos/pr-car-market/actions/workflows/ci.yml/badge.svg)](https://github.com/Sacarianos/pr-car-market/actions/workflows/ci.yml)

**What do used cars really ask for in Puerto Rico?** This project reads thousands of local car ads
from [ClasificadosOnline](https://www.clasificadosonline.com), works out a fair asking price for a
model, year and mileage, and compares it with what the same car asks in the United States.

It is a personal, non-commercial project. The website it will feed is
[pr-car-market.vercel.app](https://pr-car-market.vercel.app), which is **still being built** and
shows no prices yet ([its code](https://github.com/Sacarianos/pr-car-market-web)).

[What it found](#what-it-found) ·
[How it works](#how-it-works) ·
[Limits](#the-honest-limits) ·
[Care and privacy](#care-and-privacy) ·
[Run it](#run-it) ·
[Code map](#map-of-the-code)

## What it found

As of December 31, 2026. Every price here is an **asking price**. Nobody sees what a car sold for.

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
  us(["US dealer ads<br>from Auto.dev"]) --> ussaved["Save each answer"]
  ussaved --> gap
  fair -.-> web(["Website,<br>being built"])
  gap -.-> web
  classDef good fill:#d3f0dc,stroke:#2d8a4e,color:#10351d
  class fair,gap good
```

The saved pages are kept, so the database can be rebuilt at any time without visiting the site
again. It is all plain code. No AI reads the ads or guesses a price.

### One update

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
  accTitle: One update
  accDescr: It looks for new ads. If that went well, it rechecks the older ones. If anything looks like a block, it stops and keeps what it saved.
  start(["Start"]) --> new["Look for new ads,<br>one page at a time"]
  new --> ok{{"Any problem?"}}
  ok -->|no| search["Read the search results<br>of every make"]
  ok -->|yes| stop(["Stop"])
  search --> open["Open ads with a new price,<br>ads no longer listed,<br>and older ones we missed"]
  open --> odd{{"Looks blocked?"}}
  odd -->|yes| stop
  odd -->|no| tell["Say how many<br>ads it found"]
  tell --> done(["Finished"])
  classDef good fill:#d3f0dc,stroke:#2d8a4e,color:#10351d
  classDef bad fill:#fbdcd8,stroke:#c0392b,color:#4a120b
  class done good
  class stop bad
```

It can stop at any page, not only at the end of a step, and it keeps what it saved until then. It
stops at once if the site refuses a page, and after a few in a row if pages time out or can't be
read.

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

"Like it" means the same version, up to a year older or newer, with US ads that reach the car's year and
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
- **The history is short.** It started in December 2026, so it can't show trends yet.

## Care and privacy

- **Slow and light.** It opens one page at a time, with a pause in between, and loads no photos.
- **It stops when told no.** One refused page ends the update.
- **No personal details.** Seller names and phones are never published, and the collected ads are not
  in this repo.

## Run it

You need [uv](https://docs.astral.sh/uv/), `git`, `gh`, `jq`, `make`,
[gitleaks](https://github.com/gitleaks/gitleaks) and Postgres (`sudo apt install postgresql`).

```bash
uv sync
uvx pre-commit install
make check
```

The repo has no ads in it, so the reports need data you collect yourself. Put `uv run car-market`
before each of these, like `uv run car-market report`:

| Command | What it does |
|---|---|
| `scrape --start ID --live` | Saves a first few ads, from that ad number on |
| `update --live` | Saves the new ads, then looks for new prices and removed ads |
| `load` | Puts the saved pages in the database |
| `report` | Shows how many ads count, and why not all |
| `us-prices --live` | Saves US ads from Auto.dev, with your own free key |
| `us-gap` | Compares asking prices here with the US |
| `upload` | Saves the numbers for the website in `data/upload/`, to look at |
| `upload --live` | Sends them |

Without `--live`, nothing touches the ads site, Auto.dev, or the website. `make notebook` opens tables, charts, and
the fair price of a car you choose.

Only the fields of [docs/public-data.md](docs/public-data.md) can go to the website, and never a text
that a seller wrote. It shows the old numbers until all of the new ones are in. After the first
upload by hand, each `update` uploads its numbers too.

## How it is tested

`make check` runs everything, and GitHub runs the same command on every change: over 700 tests,
strict types, code style, a search for leaked passwords, and a check for known security problems in
the packages it uses.

The tests never touch the ads site. The ones that need a browser open a small made-up site that times
out, redirects and refuses on purpose. The upload goes into a database that lives only on this
computer, with the website's own tables.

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
| Compare the regions | `regions.py`, `towns.py` |
| Send the numbers to the website | `public.py`, `upload.py` |
| The commands | `cli.py` |

The tables and charts are in [notebooks/market.ipynb](notebooks/market.ipynb).
