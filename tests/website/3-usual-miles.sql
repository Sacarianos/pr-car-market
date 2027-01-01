-- The middle miles of that year's ads. With fewer than 8, of its similar ads. The page of a car
-- starts there.
alter table model_years
  add column usual_miles integer check (usual_miles between fewest_miles and most_miles),
  drop constraint both_miles,
  add constraint all_miles check (num_nonnulls(fewest_miles, most_miles, usual_miles) in (0, 3));
