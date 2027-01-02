-- How many of the ads here don't say if the car is 2WD or 4WD. Only for the models where that matters.
alter table versus_us
  add column no_drive_ads smallint,
  add constraint no_drive check (
    no_drive_ads is null or (gap is not null and no_drive_ads between 1 and here_ads)
  );
