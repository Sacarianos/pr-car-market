# The same car in each region

This tells if the same car asks more in one region of Puerto Rico than on the whole island. The code
is `src/car_market/regions.py`, and the towns of each region are in `src/car_market/towns.py`.

## How it works

1. Each used ad with a price, miles, and a town is compared with similar ads from the whole island:
   the same model, up to a year older or newer, and the same kind of seller (dealer or owner). The
   ad isn't compared with itself.
2. The prices of the similar ads are first adjusted to the year and miles of the ad. It takes 8 or
   more, and they must reach those miles. An ad without them is left out.
3. The ad's difference is how far it is, in percent, from the middle price of its similar ads.
4. The region gets the middle difference of its ads.
5. The margin says how far chance alone could move that difference. It counts sellers, not ads: 200
   ads from one dealer are one opinion about prices, not 200. The code picks as many sellers as the
   region has, at random and with repeats, 20,000 times, each with all of its ads. The margin holds
   99% of the middle differences that come out.

Beside it goes the middle price of every used ad of the region, which does mix different cars.

## The rule, written on January 1, 2027, before seeing any result of this method

- **More expensive** or **cheaper**: the difference is 2% or more, and the whole margin is on that
  same side of zero.
- **About the same**: everything else.
- **No number**: fewer than 30 sellers with an ad that could be compared.

The margin is a 99% one. With 6 regions looked at each time, a 95% margin would call one different
by chance about one time in four. Under 2%, a $20,000 car changes by less than $400.

One thing changed after the first result: the picks went from 2,000 to 20,000, because Sur, right at
the edge of the rule, came out "more" or "same" by luck. The rule itself didn't change.

## Limits

- It doesn't compare trims. A region with more of the expensive versions looks more expensive.
- These are asking prices. Nobody sees the price of the sale.
- The town is the one in the ad. The buyer and the car can be from another one.
- "The whole island" includes the region itself, so a big region like Metro is partly compared with
  itself, and its difference comes out a little smaller.
- An ad that is gone still counts, as in the rest of the analysis. So a region's number changes
  slowly.
- A town outside of Puerto Rico, or none, is in no region. Each update says how many ads have that.

## What is saved

Each update that reaches the website saves its result in `data/regions/`, one file for each day. A
saved day is never changed. The website gets every saved day, so one that failed to upload goes with
the next.
