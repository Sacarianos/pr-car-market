-- Sometimes the ads can't tell how much the price drops with miles. Then the drop is missing, never $0.
-- "check7" was: all of fewest_miles, most_miles, and miles_drop, or none of them.
alter table model_years
  drop constraint model_years_check7,
  add constraint both_miles check (num_nonnulls(fewest_miles, most_miles) in (0, 2)),
  add constraint miles_from_8_ads check (fewest_miles is null or similar_ads >= 8),
  add constraint drop_has_miles check (miles_drop is null or fewest_miles is not null);
