-- Many ads don't say if a car is 2WD or 4WD. For the models where that matters, the gap if all of those
-- were one, and if all were the other.
alter table versus_us
  add column two_wheel_gap smallint,
  add column four_wheel_gap smallint,
  add constraint both_drives check (
    num_nonnulls(two_wheel_gap, four_wheel_gap) in (0, case when gap is null then 0 else 2 end)
  );
