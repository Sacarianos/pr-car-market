# Spec: PR car market

## Goal

Collect every vehicle ad on clasificadosonline.com once a day, keep the history, then build a
website that shows what the market looks like for a model and year. Phase 1 is the collector.
The website gets its own spec after we see real data.

## Before the first live run (human)

- [ ] Read the site's terms. If they ban scraping, ask for permission before going on.
- [ ] Save about 10 ad pages and 3 search pages by hand from a browser.

## What we know about the site

Checked by hand on December 2, 2026. Treat it as a starting point and confirm it on saved pages.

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
| `ad_id` | int | URL |
| `title` | text | `span.Tahoma14blacknound > strong` |
| `make_id`, `model_id`, `year` | int | query of `a[href*="UDTListMarcaModeloY.asp"]` |
| `price` | int or null | first `$` amount in `span.Tahoma14blacknound` |
| `mileage` | int or null | `Millaje - 64237` |
| `transmission` | text | `Transmision Automatica` or `Standard` |
| `fuel` | text or null | between year and price, `Hibrido` |
| `town` | text | `Pueblo: Camuy` |
| `dealer_id` | int or null | `ID` in `a[href*="PartnersListingTranspID.asp"]`; 0 = private |
| `dealer_name` | text or null | dealers only |
| `description` | text | `meta[property="og:description"]` |
| `photo_date` | date or null | `/T/YYYY/MM/DD/` in the first photo URL |

Dealer or private matched on all 22 ads checked. Confirm it on a bigger sample.

**Known bad data**
- Price is sometimes a monthly payment (`$419`) or has a typo (`$18`).
- Mileage is sometimes blank, 0, or missing zeros (`90` for 90,000).
- The title's year can disagree with the ad's year.
- Some dealers post one car under several accounts.
- `photo_date` is not the posting date. Sellers reuse photos.

## Phase 1 design

1. **Discover.** Page through search results for every make. Save each row's id, price,
   mileage, town, and dealer id as today's snapshot.
2. **Fetch.** Open an ad page only when the ad is new or its price changed. Save the raw page
   compressed under `data/`.
3. **Parse.** Saved page in, typed record out. No network. Keep raw values beside cleaned ones.
4. **Store.** `ads` (first seen, last seen), `price_history`, `dealers`, `runs`.
5. **Report.** After each run print found, new, changed, gone, and failed.

**Crawl rules:** one request at a time, 2 seconds apart, an honest user agent with a contact,
back off on 429 and 5xx, stop after 5 failures in a row. The code enforces these.

**Gone:** missing from 3 full runs in a row. A run that failed or found far fewer ads than usual
never marks an ad as gone. Gone does not mean sold.

**Privacy:** store no private seller names, phones, or emails. Raw pages contain them, so
`data/` stays off Git and off any public server.

## Issues, in order

1. Fixture tool: takes a hand-saved page, replaces names, phones, and emails, writes it to
   `tests/fixtures/`.
2. Ad page parser, against those fixtures.
3. Search page parser, against those fixtures.
4. Database and the snapshot logic (new, changed, gone).
5. Polite HTTP client. High risk: it holds the crawl rules.
6. `car-market scrape --live`, one make first, able to resume after a crash.
7. All makes, split by year at the 3,000 limit.
8. Daily schedule and a run summary.

## Done when

- It runs 7 days in a row without help.
- 50 random ads, checked by hand, match the site.

## Open questions

- Database: SQLite is enough to start. Postgres if the website needs it.
- Where the daily run lives. A laptop that sleeps will miss days.
