-- The finished numbers, as `pr-car-market` uploads them. Only the fields of its list may be here:
-- https://github.com/Sacarianos/pr-car-market/blob/main/docs/public-data.md
-- `tests/database.test.ts` has the line of each column, and fails for a column without one.

-- Names only: Latin letters, numbers, and a few signs. No car or town has 7 digits in its name, so a
-- phone can't get in. A name of a person can, so the laptop never sends a text that a seller wrote.
create domain name_text as text check (
  length(value) between 1 and 60
  and value ~ '^[A-Za-zÀ-ÖØ-öø-ÿ0-9 .,&/()+''!-]+$'
  and length(regexp_replace(value, '\D', '', 'g')) < 7
);
create domain ads_count as integer check (value >= 0);
create domain dollars as integer check (value > 0);
create domain verdict as text check (value in ('more', 'less', 'same'));

-- One row: the whole market.
create table market (
  only_one boolean primary key default true check (only_one),
  ads ads_count not null,
  ads_on date not null,
  us_on date
);

create table regions (
  region name_text primary key
);

create table towns (
  town name_text primary key,
  region name_text not null references regions,
  ads ads_count not null
);

create table models (
  slug text primary key check (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    and length(regexp_replace(slug, '\D', '', 'g')) < 7
  ),
  make name_text not null,
  model name_text not null,
  body text not null check (body in ('car', 'suv', 'pickup', 'van')),
  ads ads_count not null,
  unique (make, model)
);

-- "ads" are of that year, and only the ones with a price that counts. "similar_ads" are up to a year
-- older or newer, and also say their miles.
create table model_years (
  slug text references models on delete cascade,
  year smallint check (year between 1900 and 2100),
  ads ads_count not null,
  low dollars,
  high dollars,
  lot_under integer, -- Can be under 0 when the prices are far apart.
  lot_over dollars,
  lot integer[] check (
    cardinality(lot) = 12 and 0 <= all (lot) and array_position(lot, null) is null
  ),
  dealer_ads ads_count not null,
  dealer_price dollars check (dealer_price is null or dealer_ads >= 8),
  owner_ads ads_count not null,
  owner_price dollars check (owner_price is null or owner_ads >= 8),
  similar_ads ads_count not null,
  fewest_miles integer check (fewest_miles >= 0),
  most_miles integer check (most_miles >= fewest_miles),
  miles_drop integer check (miles_drop >= 0),
  year_drop integer check (year_drop >= 0),
  primary key (slug, year),
  unique (slug, year, similar_ads),
  check (dealer_ads + owner_ads = ads),
  -- All of the price or nothing of it, and never from fewer than 8 ads.
  check (num_nonnulls(low, high, lot_under, lot_over, lot) in (0, 5)),
  check (low is null or ads >= 8),
  check (lot_under <= low and low <= high and high <= lot_over),
  check (num_nonnulls(fewest_miles, most_miles, miles_drop) in (0, 3)),
  check (num_nonnulls(miles_drop, year_drop) = 0 or similar_ads >= 8)
);

-- The price of each year at each 10,000 miles. Every price carries its number of ads.
create table model_prices (
  slug text,
  year smallint,
  miles integer check (miles between 10000 and 150000 and miles % 10000 = 0),
  low dollars not null,
  middle dollars not null,
  high dollars not null,
  similar_ads ads_count not null check (similar_ads >= 8),
  primary key (slug, year, miles),
  foreign key (slug, year, similar_ads) references model_years (slug, year, similar_ads)
    on delete cascade on update cascade,
  check (low <= middle and middle <= high)
);

-- A model has a gap, or the reason why it has none. "here_ads" are the dealers' ads that could be
-- compared. The website writes the reason in both languages.
create table versus_us (
  slug text primary key references models on delete cascade,
  gap smallint,
  here_ads ads_count not null,
  us_ads ads_count,
  versions name_text[] check (
    cardinality(versions) > 0 and array_position(versions, null) is null
  ),
  no_gap_reason text check (no_gap_reason in ('few_matches', 'versions_unknown')),
  example_year smallint,
  example_version name_text,
  example_miles integer check (example_miles >= 0),
  example_here dollars,
  example_us dollars,
  example_apart integer generated always as (abs(example_here - example_us)) stored,
  example_here_ads ads_count check (example_here_ads >= 8),
  example_us_ads ads_count check (example_us_ads >= 8),
  check (num_nonnulls(gap, no_gap_reason) = 1),
  check (num_nonnulls(us_ads, versions) = case when gap is null then 0 else 2 end),
  check (gap is null or (here_ads >= 8 and us_ads >= 8)),
  -- Some models have enough ads for a gap, but no year and version with enough for an example.
  check (
    num_nonnulls(
      example_year, example_version, example_miles, example_here, example_us, example_here_ads,
      example_us_ads
    ) in (0, case when gap is null then 0 else 7 end)
  )
);

-- What the same car asks in each region, after each update.
create table region_results (
  region name_text references regions,
  ads_on date,
  ads ads_count not null,
  middle dollars,
  difference numeric(4, 1),
  margin_low numeric(4, 1),
  margin_high numeric(4, 1),
  counts_as verdict,
  primary key (region, ads_on),
  check (num_nonnulls(middle, difference, margin_low, margin_high, counts_as) in (0, 5)),
  check (middle is null or ads >= 8),
  check (margin_low <= difference and difference <= margin_high)
);

-- How prices moved in a month: of the whole market without a "slug", or of one model.
create table month_results (
  slug text references models on delete cascade,
  month date not null check (extract(day from month) = 1),
  ads ads_count not null,
  middle dollars,
  change numeric(4, 1),
  margin_low numeric(4, 1),
  margin_high numeric(4, 1),
  counts_as verdict,
  unique nulls not distinct (slug, month),
  check (num_nonnulls(change, margin_low, margin_high, counts_as) in (0, 4)),
  check (num_nonnulls(middle, change) = 0 or ads >= 8),
  check (margin_low <= change and change <= margin_high)
);

-- Recalls and stars come from NHTSA, and gas from the EPA. Each with its date.
create table safety (
  slug text references models on delete cascade,
  year smallint,
  recalls smallint check (recalls >= 0),
  stars smallint check (stars between 1 and 5),
  nhtsa_on date,
  miles_per_gallon smallint check (miles_per_gallon > 0),
  epa_on date,
  primary key (slug, year),
  check (num_nonnulls(recalls, stars) = 0 or nhtsa_on is not null),
  check (miles_per_gallon is null or epa_on is not null)
);

-- One ad each. The website can't read this one until the owner says yes to the Deals page.
create table deals (
  link text primary key check (
    link ~ '^https://www\.clasificadosonline\.com/UDTransDetail\.asp\?AutoNumAnuncio=[1-9]\d{0,11}$'
  ),
  slug text not null references models on delete cascade,
  year smallint not null,
  miles integer not null check (miles >= 0),
  price dollars not null,
  percent_under smallint not null check (percent_under between 1 and 99),
  similar_ads ads_count not null check (similar_ads >= 8),
  town name_text not null references towns,
  seller text not null check (seller in ('dealer', 'owner')),
  checked_on date not null
);

-- The website reads, and the laptop writes. Neither can change the tables. Each gets its password
-- when the database is set up, never here. A new table is closed to both until it is added here.
create role website nologin;
create role uploader nologin;
alter role website set default_transaction_read_only = on;
revoke all on schema public from public;
do $$ begin execute format('revoke temporary on database %I from public', current_database()); end $$;
grant usage on schema public to website, uploader;
grant select on
  market, regions, towns, models, model_years, model_prices, versus_us, region_results,
  month_results, safety
  to website;
grant select, insert, update, delete on
  market, regions, towns, models, model_years, model_prices, versus_us, region_results,
  month_results, safety, deals
  to uploader;
