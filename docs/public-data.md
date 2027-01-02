# What goes public

Every number and field that the online database may get. Nothing outside of this list is uploaded,
and a new field needs a new line here first. The owner approved it on December 31, 2026:

- **Lines 1 to 24** go to the database, and the website shows them.
- **Lines 25 to 30** go to the database too, but the website can't read them until the owner says yes
  to the Deals page.

The cars in the examples are made up. "Page" is where the website uses it.

## Before the first upload

- [x] The owner decided about the terms of ClasificadosOnline: go ahead, December 31, 2026. Its
      automatic reply that month allowed collecting the data for **non-commercial use only**, so the
      site can't sell anything, show ads, or charge.
- [x] The owner saw the prices of the 12 most listed cars, asked for more usual miles, saw them again
      corrected, and said to go on, December 31, 2026.

## A. The whole market

| # | Field | Example | Page |
|---|---|---|---|
| 1 | Used car ads counted | 16,650 | Home |
| 2 | Date of the last update | December 28, 2026 | Every page |
| 3 | Ads in each town, and the town's region | Ponce: 690, Sur | Home |

## B. Each model

| # | Field | Example | Page |
|---|---|---|---|
| 4 | Make, model, and kind of body | Yunque Coquí, sedan | Every page |
| 5 | Its number of used ads | 640 | Home, Car |

## C. Each model and year

A price needs 8 ads or more. With fewer, only the number of ads goes up.

| # | Field | Example | Page |
|---|---|---|---|
| 6 | Number of ads | 64 | Home |
| 7 | The middle half of the asking prices | $19,000 to $22,000 | Home |
| 8 | How many ads ask each price, in 12 steps | 1, 4, 5, 7, 8, 8, 8, 8, 6, 5, 3, 1 | Home |
| 9 | Middle price and number of ads, from dealers | $21,200, 40 ads | Home |
| 10 | The same, from owners | $18,700, 24 ads | Home |
| 11 | Middle price and middle half at each 10,000 miles | 50,000 miles: $20,900, from $19,500 to $22,300 | Car, Check a price, Budget |
| 12 | Number of similar ads, their fewest and most miles, and the usual miles of that year | 138 ads, 8,000 to 145,100 miles, usually 51,000 | Car |
| 13 | How much the price drops with miles | $8,800 less from 10,000 to 140,000 | Car |
| 14 | How much the price drops each year | $1,700 a year | Car, Budget |

## D. Here against the US

The US prices come from Auto.dev, and each page shows its badge. No ad from Auto.dev goes up, only
these results.

| # | Field | Example | Page |
|---|---|---|---|
| 15 | The gap, in percent | 28% more here | Home, Car, Here vs. US |
| 16 | An example car: year, version, and miles | 2021 SE, 45,000 miles | Home, Car |
| 17 | Its middle price from dealers here and in the US | $21,500 and $16,800 | Home, Car |
| 18 | Number of ads on each side | 33 and 96 | Home, Car |
| 19 | The versions that were compared | SE, LE | Here vs. US |
| 20 | Why a model has no score, or isn't sure: how many ads don't say 2WD or 4WD | Only 5 ads with a clear version. 105 ads don't say it | Here vs. US |
| 21 | Date of the US prices | December 1, 2026 | Same pages |

## E. Each region, and over time

| # | Field | Example | Page |
|---|---|---|---|
| 22 | For each of the 6 regions: middle price, difference for the same car, its margin, number of ads, and if that counts as more, less, or the same | Oeste: $21,000, 1% less, give or take 2%, 600 ads, the same | Home |
| 23 | The same results, and those of the whole market and each model, for each month | March: 0.5% more, 9,000 ads | Ups and downs |

## F. Safety and gas, from the US government

| # | Field | Example | Page |
|---|---|---|---|
| 24 | Recalls, safety ratings, and gas use of each model and year, with their source and date | 2 recalls, 5 stars, 33 miles per gallon | Car |

## G. Single ads, only for Deals

This is the only group about one ad and not about many. The database keeps it in its own table, which
the website has no permission to read yet.

| # | Field | Example | Page |
|---|---|---|---|
| 25 | Year, make, and model | Yunque Coquí 2021 | Deals |
| 26 | Miles and asking price | 48,000 miles, $15,900 | Deals |
| 27 | How far under similar cars it is | 24% less than 138 similar ads | Deals |
| 28 | Town, and if a dealer or an owner sells it | Ponce, owner | Deals |
| 29 | Link to the ad at ClasificadosOnline | | Deals |
| 30 | The day it was last checked | December 28, 2026 | Deals |

An ad leaves the website when it is gone, or when nobody checked it for 10 days.

## How the upload treats the odd cases

- Prices are rounded to $100, and the usual miles to 1,000.
- The usual miles are the middle ones of that year's ads. With fewer than 8, of its similar ads.
- "Used ads" are the ones marked used, without repeats. An ad that is gone still counts, as in the
  rest of the analysis.
- **Ford Bronco:** the site mixes it with the Bronco Sport, and most of the plain Bronco's ads don't
  say which one it is. The ones that do are the pricier, so it gets its number of ads and its
  comparison with the US, and no price. The Bronco Sport gets everything.
- **Ford Raptor:** its own model here and in the comparison, although the US calls it an F-150.
- A price drop (lines 13 and 14) is missing when the ads can't show one, and never $0 for that.
- A model whose name isn't a plain name, or an ad with an impossible year, is left out.
- An example car (line 16) needs 8 ads on both sides, and a gap within 5 points of its model's.
  Otherwise there is none.
- **2WD or 4WD** (line 20): goes up only when half or more of the ads don't say it, and it matters. To
  know if it matters, those same ads are compared with US ads that are 2WD, and with US ads that are
  4WD. It takes 8 ads that can be compared with both, and 5 points or more between the two results.
  The two results stay on the computer: they come from fewer ads than the gap of line 15.
- **Regions** (line 22): how they are compared, and when one counts as more or less, is in
  `docs/regions.md`. The number of ads is of the ones that could be compared.
- When two models of the site get the same address, the one the site added first keeps it and the
  other is left out.
- The log of each upload names everything that was left out.

Lines 23 and 24 wait for the issues that work them out, and group G for its own.

## Never leaves the laptop

A test must fail if any of these would be uploaded:

- Seller or dealer names, and their numbers on the site
- Phones and emails
- The title, the description, and the photos of an ad. People write phones in the title too
- Saved pages, and the database itself
- Anything from an ad that isn't in group G
- What a visitor types, such as their pay. It never leaves their phone
