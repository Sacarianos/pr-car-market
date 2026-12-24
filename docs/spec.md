# Spec: PR car market

## Goal

Collect every vehicle ad on clasificadosonline.com once a day, keep the history, then build a
website that shows what the market looks like for a model and year. Phase 1 is the collector.
The website gets its own spec after we see real data.

## Before the first live run (human)

- [x] Ask for permission. An automatic reply in December 2026 allowed collecting the data for
      non-commercial use only. Keep a copy of it outside Git.
- [ ] Read the site's terms and check that they agree with that reply.
- [ ] Ask the site to let the collector through. It answers 403 to curl and to headless
      Chrome, but loads in a normal browser.
- [ ] Save about 10 ad pages and 3 search pages by hand from a browser.

## What we know about the site

Checked by hand on December 2, 2026. The ad page fields were confirmed on one dealer ad and one
private ad on December 24. The search page still needs a saved page.

**Ad ids go up over time.** Across 41 ads, id order matched photo date order in 801 of 820 pairs.
Ids rose by about 620 a day in December. Not every id has to be a car ad.

**robots.txt**, read December 24, 2026: bans `anthropic-ai`, `Claude-Web`, `GPTBot`, `CCbot`, and
three other named bots from the whole site. Everyone else is only kept out of `/tomtom-sdk/`. It
says nothing about commercial use and sets no crawl delay.

**Encoding:** `windows-1252`.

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
| `ad_id`, `dealer_id` | int | `AddDataLog(1, ad, dealer, ...)` in a script; dealer 0 = private |
| `title` | text | `span.Tahoma14blacknound > strong` |
| `make_id`, `model_id`, `year` | int | query of `a[href*="UDTListMarcaModeloY.asp"]` |
| `make`, `model` | text | `a[href*="UDTransListingADV.asp?Modelo="]`, `RAM - 1500` |
| `price`, `price_note` | int or null, text or null | `$43,992 , Liquidación`, after the year. The note is free text the seller types. |
| `mileage` | int or null | `Millaje - 64237` |
| `transmission` | text or null | `Transmision Automatica` or `Standard` |
| `fuel` | text or null | between year and price, `Hibrido`. Not confirmed on a saved page. |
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

1. **Find new ads.** Count up from the highest saved id. Stop after 100 misses in a row and retry
   recent gaps the next day. The first run starts 30 days back, about 18,600 ids.
2. **Recheck.** Open each active ad about once a week for price changes and removals. Save every
   raw page compressed under `data/`.
3. **Parse.** Saved page in, typed record out. No network. Keep raw values beside cleaned ones.
4. **Store.** `ads` (first seen, last seen), `price_history`, `dealers`, `runs`.
5. **Report.** After each run print found, new, changed, gone, and failed.

**Crawl rules:** one request at a time, 2 seconds apart, in a visible browser window that keeps
its own user agent. No photos or scripts. No disguise to get past a block. Stop at once on a 403.
Never follow a redirect: count it as a miss. Back off on timeouts, 429, and 5xx, and stop after 5
failures in a row. The code enforces these, and only the human runs it.

**Gone:** the ad page says it is no longer available. We need a saved removed ad to see how that
looks. A 403, a timeout, or a page we can't parse never marks an ad as gone. Gone does not mean
sold.

**Seller contact details:** names, phones, and emails are public in the ads, so the collector may
store them. All scraped data, saved pages included, stays local in `data/`, which Git ignores.

## Issues, in order

1. Ad page parser and `car-market parse`, against made-up pages in `tests/fixtures/` that copy the
   structure of the real ones in `data/`. No real ads in Git.
2. Tell a removed ad, an id that never existed, and a blocked request apart.
3. Database and the snapshot logic (new, changed, gone).
4. `car-market scrape --live`: a browser window that walks ad ids and resumes after a crash. High
   risk: it holds the crawl rules.
5. Find new ads daily: start from the highest saved id and retry recent gaps.
6. Weekly rechecks.
7. Daily schedule and a run summary.

## Done when

- It runs 7 days in a row without help.
- 50 random ads, checked by hand, match the site.

## Open questions

- Search pages show 30 ads each. If they include prices, they may beat weekly rechecks.
- Database: SQLite is enough to start. Postgres if the website needs it.
- Where the daily run lives. A laptop that sleeps will miss days.
