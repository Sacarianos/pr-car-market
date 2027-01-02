# Spec: PR car market

## Goal

Collect every vehicle ad on clasificadosonline.com once a day, keep the history, then build a
website that shows what the market looks like for a model and year. Phase 1 is the collector.
`notebooks/market.ipynb` looks at the data. The website gets its own spec after we see real data.

The project is personal and non-commercial. The site shows totals and typical prices, never seller
details or copied ads. `docs/public-data.md` lists every field that may go public.

## Before the first live run (human)

- [x] Ask for permission. An automatic reply in December 2026 allowed collecting the data for
      non-commercial use only. Keep a copy of it outside Git.
- [ ] Read the site's terms and check that they agree with that reply.
- [ ] Ask the site to let the collector through. It answers 403 to curl and to headless
      Chrome, but loads in a normal browser.
- [ ] Save about 10 ad pages and 3 search pages by hand from a browser.

## What we know about the site

Checked by hand on December 2, 2026. The ad page fields were confirmed on one dealer ad and one
private ad on December 24, and the search page on a saved one on December 28.

**First live batch**, December 24, 2026: the collector loaded 20 of 20 ads in a visible browser
window, and all 20 parsed. 11 were new cars and 9 were used.

**Ad ids go up over time.** Across 41 ads, id order matched photo date order in 801 of 820 pairs.
Ids rose by about 620 a day in December. Not every id has to be a car ad.

**robots.txt**, read December 24, 2026: bans `anthropic-ai`, `Claude-Web`, `GPTBot`, `CCbot`, and
three other named bots from the whole site. Everyone else is only kept out of `/tomtom-sdk/`. It
says nothing about commercial use and sets no crawl delay.

**Encoding:** mixed on one page. The site says `windows-1252`, but titles, towns, seller names, and
price notes come as UTF-8.

**Search page:** `/UDTransListingADV.asp`, GET. 30 ads per page.

| Param | Meaning |
|---|---|
| `Marca`, `Modelo` | make id, model id (0 = all models) |
| `TipoC` | vehicle type (0 = all) |
| `RESPueblos` | town (`%` = all) |
| `FromYear`, `ToYear`, `LowPrice`, `HighPrice` | ranges |
| `IncPrecio=1`, `AccessM=0`, `Key=` | sent by the site's own form |
| `offset` | 0, 30, 60... |

- Results stop at 3,000. Search per make, and split by year when a make reaches the limit.
- Make and model ids are in the page source of `/Transportation.asp`.
- Rows sit in nested tables. Use the row that has both the thumbnail link and the
  `PartnersListingTranspID` link.

**Ad page:** `/UDTransDetail.asp?AutoNumAnuncio={id}`

| Field | Type | Where |
|---|---|---|
| `ad_id`, `dealer_id` | int | `AddDataLog(1, ad, dealer, ...)` in a script; dealer 0 = private, and some dealers have a negative number |
| `title` | text | `span.Tahoma14blacknound > strong` |
| `make_id`, `model_id`, `year` | int | query of `a[href*="UDTListMarcaModeloY.asp"]` |
| `make`, `model` | text | `a[href*="UDTransListingADV.asp?Modelo="]`, `RAM - 1500` |
| `price`, `price_note` | int or null, text or null | `$43,992 , Liquidación`, right after the year. The note is free text the seller types, and stands alone when there is no price. Any other form, such as `$7.900`, is null with a warning. |
| `mileage` | int or null | `Millaje - 64237` |
| `transmission` | text or null | `Transmision Automatica` or `Standard` |
| `fuel` | text or null | between year and price, `Hibrido`, confirmed on a saved page. Blank on most ads. |
| `condition` | text or null | file name of the badge image beside the price: `Usado_Small.png` is `Usado`, `trans_listing_new_car_no_backg.png` is `Nuevo`. Anything else is null with a warning. |
| `town` | text or null | `Pueblo: Camuy` |
| `vehicle_type_id` | int or null | `TipoC` in `a[href*="UDTListCategoria.asp"]`; 1 auto, 12 pickup, 13 SUV, 15 van |
| `seller_name` | text or null | `.contact-card__seller span` |
| `phones` | list | `tel:` links in `.contact-card` |
| `inbox_id` | int or null | fourth value in `openInboxModal(...)`; may identify the seller |
| `description` | text or null | `span.comment.more`. The meta tag adds "Puerto Rico" to the end. |
| `photo_urls` | list | `a#Trans` and `a[data-zoom-id="Trans"]`. Links only, no images. |
| `photo_date` | date or null | `/T/YYYY/MM/DD/` in the first photo URL |

The page has no posting date and no VIN. Trim, color, and engine appear only in free text.

**Known bad data**
- Price is sometimes a monthly payment (`$419`) or has a typo (`$18`).
- Mileage is sometimes blank, 0, or missing zeros (`90` for 90,000).
- The title's year can disagree with the ad's year.
- Some dealers post one car under several accounts.
- `photo_date` is not the posting date. Sellers reuse photos.

## Phase 1 design

1. **Find new ads.** The `daily` command starts 620 ids, about a day, before the highest saved id
   and counts up, so it retries recent gaps and catches up on missed days. It ends after 100 misses
   in a row: in the first 13,000 ids the longest run was 8. The first run starts 30 days back,
   about 18,600 ids, with `scrape`.
2. **Recheck.** The `recheck` command reads the search results of every make we have, because they
   show each ad's price, 30 ads a page (seen on a saved page, December 28, 2026). A make at the
   3,000 limit is split by year. It opens an ad only when its price is different, when it isn't
   listed, when it was gone and is listed again, or, up to 2,000 a run, when we never saved it. One
   it opened in the last 5 days waits, except after its first save, so a quick sale is seen.
   Ads whose page could not be read before are tried again at
   the end, 5 a run.
   New copies go to `data/pages/rechecks/`, one folder a run, and results pages to
   `data/searches/`. Ads newer than the last daily run are left to it, because it starts from the
   newest saved ad. A make we have no ad from is not searched. When one make and year alone reaches
   the limit, only that one is skipped, and the run says so. A page can list the same ad twice, and
   the last pages of a search can be all ads without a price: both are read. One run opens 3,000 ads and reads 3,000
   results pages at most.
3. **Parse.** Saved page in, typed record out. No network. Keep values as the
   ad wrote them.
4. **Store.** `car-market load` fills one SQLite file, `data/market.db`: `ads` (latest values,
   first seen, last seen), `price_history` (a row when a price we could read changes), `gone`
   (when an ad was first seen gone, and when it came back), and `pages` (what is already loaded).
   Dates come from the save time inside each compressed page, so first
   seen is the day we saved the ad, not the day it was posted. The file can always be rebuilt from
   the saved pages: after a parser change, delete it and load again. Pages in `not_ads/` load
   only if the parser can now read them as their own ad, or if they show that a loaded ad is gone.
   The rest are counted, and named unless the site says the ad was removed.
5. **Report.** After each run print found, new, changed, failed, gone, and back.
   `car-market report` shows how many ads changed price, ask less or more now, and are gone.
   A Windows notification says why a run stopped early, or when some saved ads did not load. For
   `daily`, it also says when the run found no new ads, or when it ended on pages without the site's
   "Anuncio no disponible", because a block or a new page design would look like that. For
   `recheck`, it also says what the run could not read or left for another run. An `update`
   with no problem shows how many ads it found and opened.

6. **Repeat.** `car-market update` runs `daily`, then `recheck`, and a Windows task starts it about
   twice a week (`make schedule`). It is due at 7 PM, 3 days after the last one, and stays due until
   one finishes, so a laptop that was off catches up. One that stopped waits for the next 7 PM, and
   never goes back sooner by itself. A daily run with a problem ends the update
   there, because the site may be blocking. Ads that don't load are not that kind of problem. A
   lock lets only one run open the site at a time.

7. **Upload.** `car-market upload` works out the numbers of `docs/public-data.md` and sends them to
   the website's database. After the first one by hand, each `update` that finishes does it too. All
   the numbers change at once or none do. It stops, and the website keeps its old numbers, when a
   field isn't on the list, the website's tables changed, the website has newer numbers, or there
   are over 10% fewer ads than online.

**Crawl rules:** one request at a time, 2 seconds apart, in a visible browser window that keeps
its own user agent. No photos or scripts. No disguise to get past a block. Stop at once on a 403.
Never follow a redirect: count it as a miss. Back off on timeouts, 429, and 5xx, and stop after 5
failures in a row. A recheck also stops after 5 results pages in a row it can't read (not counting
a make whose own ads still open), after 10 ad pages in a row that are neither an ad nor a removed
one, when two ranges of years show the same ads, or when over half of a make's prices look different
(with 20 or more to compare) and the 5 ads it then opens don't confirm it. The code enforces these.

**Gone:** a page saved after the ad says "Anuncio no disponible" and names that same ad. All 5,394
such pages saved by December 28, 2026 name their ad. A 403, a timeout, or a page we can't parse never
marks an ad as gone. Gone does not mean sold, so its last asking price still counts in the analysis.

**Seller contact details:** names, phones, and emails are public in the ads, so the collector may
store them. All scraped data, saved pages included, stays local in `data/`, which Git ignores.

## Cleaning

Every ad found is saved. These rules only decide what the analysis counts.

- **Never guess a correction.** The original value stays as written. A suspicious price is left out
  of price math. A suspicious mileage is left out only where mileage matters, because the price of
  that ad is usually fine and over 20% of used ads have no usable mileage.
- **Suspicious price:** under $500, over $1,000,000, or under a third or over four times the middle
  price of similar cars. Similar means the same model within two years, at least five of them.
- **Suspicious mileage:** a car not marked new with none or zero, or with under 1,000 miles when it
  is two or more model years old. Any car over 500,000 miles, or over 40,000 for each year of age.
- **Count likely duplicates once:** same make, model, year, and exact mileage, plus the same
  phone, stock number, or dealer. The newest ad stays. Only from 1,000 miles up, because dealers put
  the same 0, 5 or 10 on many different new cars.
- **Vehicle types:** cars (1), pickups (12), SUVs (13), vans (15), sport cars (5), and electrics
  (26). Hybrids count too, but no saved ad shows their id yet. A type we haven't seen is left out
  and counted on its own line.
- **Say what was left out:** `car-market report` shows how many ads each rule removed.

## Analysis

- Start in a Jupyter notebook. Cleaning and price math live in tested code that a website can
  reuse. A notebook is never committed with its results, because the repo is public.
- Show dealer and private prices side by side. Nobody sees sale prices, so say "asking price".
- Compare used cars only, and show the middle price with the range that holds the middle half. Under
  5 ads, show the count and no price.
- Trim comes from hand-written lists in `trims.py`, for the 10 models with the most ads. In a
  description it counts only right after the model's name, because "aros Raptor" is a part. In a
  title, short ones like SE count only there or at the start, because "se vende" is Spanish. None,
  or more than one, is unknown, and the notebook shows how many are. A version wins over its base:
  XLE Premium over XLE. An Outlander Sport is a different car, so its trims start with SPORT.
- For one car, `fair.py` takes the used ads for the same model up to 1 year older or newer, and only
  its trim when enough ads say it and they reach the car's year and mileage. Otherwise it takes every
  trim, and the notes say so. Each price is adjusted to the car's year and mileage, by how much
  those same ads change with both. It shows the middle and the middle half, for dealers, private
  sellers, and both. An Outlander is never compared with an Outlander Sport, nor a Bronco with a
  Bronco Sport, and an ad that could be either is left out. Many sellers of a Bronco Sport write
  only "Bronco", so that alone is unclear: it takes an engine or a trim that only one of them has.
- It shows no price under 8 ads, or for a year or mileage past the ones in the ads. We chose 8 by
  hiding saved ads and guessing their price. The range should hold about half of them: it held 39%
  with 5 to 7 similar ads, 42% with 8 to 11, and 48% with 50 or more. The worst miss went from 345%
  to 195% at 8 ads. The middle price missed by 10%. On the same ads, it missed by 5% with the trim
  and 8% without.
- Dealers ask more for the same model mostly because their cars are newer. Compare the same model
  and year, or show the middle year of each side.

## Against the US

`car-market us-gap` says how much more or less a used model asks here than in the United States.
`us_versions.py`, `us_download.py`, and `us_gap.py` hold it. Plain code, no model calls.

- **US ads:** Auto.dev listings, which are US dealer asking prices. `us-prices --live` asks for one
  model, version, and range of up to 4 years at a time, 20 ads a page. Every answer is saved in
  `data/us/<month>/`, which Git ignores, and is never asked for twice. A month takes about 480 of
  the free plan's 1,000 calls. It stops when fewer than 50 are left, after 550 in one run, and on a
  refused key. A version with no ad in any year is reported as a wrong name, and the run fails.
  `us-gap` uses the newest month whose download got to the end, and says when a newer one didn't.
- **Versions:** read from each ad's title and description with hand-written lists. No version, or
  two, is unknown, and the ad is not used. BMW, Mercedes-Benz, Porsche, and Genesis versions are
  codes like 40i or Carrera S. Civic Si and Type R have their own rows, as do Bronco Sport,
  Outlander Sport, and RAV4 Hybrid.
- **Not compared:** ads older than 2015, two-door Wranglers and Broncos, coupe GLC and GLE, the
  three-row Grand Cherokee L, and Corolla hatchbacks. The same year, miles, and price in two ads of
  a model is one car.
- **Same car:** US ads of the version up to a year older or newer, adjusted to the local car's year
  and miles the way `fair.py` does it. It takes 8 of them, and they must reach the car's year and
  miles. Hybrids, diesels,
  and gas cars are never mixed, with one exception: when a version has no gas car in the US, like
  the X5 45e, an ad that doesn't say hybrid is compared with the hybrids. 4x4 or 4x2 is matched
  when the ad says it, xDrive, sDrive and 4MATIC included.
- **Dealers only,** on both sides. Auto.dev has no private sellers, and ours ask less. With them the
  Accent looked 11% cheaper here. Without them it asks the same.
- **A model's gap** is the middle of each car's own gap, from 8 local ads up. No tax, no shipping.
  A model with no list of versions, or too few matched ads, is listed with the reason.

**Why not compare ads with no version against all US versions:** tested on December 30, 2026 with
US ads searched without a version. Against that mix the gap moved by more than 5 points for 26 of
35 models, and by more than 10 for 9.

**Limits**
- Only ads that state a version count. Against a mix of US versions, the ads that state none ask
  about 3 points less in the middle model, so they may be cheaper versions or cheaper cars.
- Most ads don't say 2WD or 4WD, and US ads of a model are often mostly one. `us-gap` shows the
  gap of the ads that don't say it both ways, when at least 8 of them can be compared with both. For
  Tacoma, F-150, GLC, HR-V and RAV4 it moves 5 to 12 points.
- Engines, cab and bed size, packages, color, title history, and accidents are not matched. Sellers
  here often write no more than the version.
- 20 to 40 US ads stand for a model, version, and range of years, sorted by when Auto.dev last
  updated them. Picking them again at random moves a model's gap about 2 points, and up to 5 where
  there are few.

**New cars are not compared.** Auto.dev has each style's base MSRP, without options or the
destination fee. US cars of 2026 or later with under 1,000 miles asked from 3% under it to 10% over
it for the middle half, and only 470 of 1,894 new ads here had a readable version with an MSRP for
it. A gap would mix options with price.

## Issues

The work and its order are in the GitHub issues under #3. Each one lists what blocks it.

## Done when

- 7 runs in a row finish with nothing to fix.
- 50 random ads, checked by hand, match the site.

## Open questions

- Do the results leave out ads without a price? About 7% of ours have none. If so, each is opened
  once a week. The first recheck will show it.
- What does a search with no ads look like? Until we know, the recheck opens the ads we have there,
  10 at most, and believes the search only if they are all removed. With none of ours there it
  counts the search as not proven. With all of ours there opened lately, it still opens one, to
  tell an empty search from a block.
- What counts as a good deal, and which trends to show. Decide after seeing real data.
