# Past bugs

One line per real bug. Keep it to two sentences.

## Carried over from the last project

These cost real time in an earlier data pipeline and apply here too.

- Timeouts weren't retried, only 429s and 5xx. Retry all three, with a limit.
- One failed optional call threw away a whole row. Record the gap and keep what you have.
- Ids went unchecked into URLs and file names. Validate the format first.
- Re-runs left old summary files beside new data, three separate times. Delete a run's outputs
  together, or write a new folder per run.
- Failed rows vanished from a report that looked complete. Always show how many failed.
- Parsers assumed a 200 response had the right shape. Check the shape before reading fields.
- Unknown values passed a denylist. Use an allowlist.

## This project

- A page could send the browser elsewhere, which skipped the delay and turned a 403 into retries.
  Allow only the request the code asked for, never a redirect, and test it in a real browser.
  PR #16.
- The page timeout covered the headers and not the body, so a stalled page hung the run. Put the
  whole download under the deadline. PR #16.
- One malformed optional value crashed the run and lost the page. Make it null, and save the raw
  page before parsing. PR #16.
- PR #2 removed the agent block on the site and was merged without a review. Rule changes get
  their own PR. PR #15.
- New cars came out with a blank condition and nothing said so, because their badge has no name.
  Match known values and warn on anything else. PR #17.
- One page with an absurdly long number or a broken link stopped the whole load without naming the
  page. Catch any parser crash per page, name the page, and load the rest. PR #19.
- `$7.900` was read as 7 and `$ call` as no price, with no warning, so both looked like price
  changes. Match the whole expected form, and warn on anything else. PR #20.
- "en stock 2018" and "todo stock 50000 millas" were read as stock numbers, so different cars could
  look like repeats. Accept only a marked number or one shaped like T1234567. PR #21.
- A notebook chart failed to draw and Jupyter still called the run a success. Look for error output
  in every cell, not only at the exit code. PR #23.
- A daily run that only filled an old gap counted as finding new ads, so it ended without a warning.
  Count only ids above the last newest ad as new. PR #24.
- Ads from dealers with a negative number were set aside as "not an ad", 34 in the first 18,600 ids,
  and nothing said so. Look at what a filter leaves out, not only at what it keeps. PR #25.
- An ad already gone and still gone on a recheck was in none of the load's counts. Work out the
  totals from what changed over the whole load, so every ad lands in one. PR #27.
- A page in a subfolder of `not_ads` was skipped and nothing said so, because two searches each left
  it to the other. List the files once and split that list. PR #27.
- A make with every ad sold looked like a results page we couldn't read, so its ads were never marked
  gone, and five such makes would have stopped every run. Check what an empty answer does. PR #28.
- Older ads we couldn't read were tried first on every run, so 10 of them would have stopped each one
  at the same place. Put what failed before behind what was never tried, with a limit. PR #28.
- If the site had moved its prices, every ad would have looked changed and been opened. A field that
  goes missing everywhere is an error, and a run needs a limit on its requests. PR #28.
- One full make and year turned off the search for removed ads in all its other years. When a part
  fails, keep what the other parts found. PR #28.
- A blocked results page passed as an empty search where we had no ads to check it with: "all of
  ours are gone" is also true of none. Handle zero by itself, and report it. PR #28.
- Our own ads that opened to a page we couldn't read counted as opened fine and were tried first
  every run. Count them apart, say so, and leave them for the end. PR #28.
- Ads loaded from `not_ads` after a parser fix looked never saved, so they took every retry on every
  run. Ask the database what we have, not only the folder. PR #28.
- With no ad due to be opened, a block was called normal and the run kept searching. A check that
  looked at nothing proves nothing. PR #28.
- If the site ignored the years, splitting a full make would have sent 4,055 searches, and none
  would have looked wrong. Limit every kind of request, not only the common one. PR #28.
- Older ads the site once called not available were limited like pages we couldn't read, so 5 a run
  were filled in. Look at what a saved page says, not only at which folder it is in. PR #28.
- Everyday Spanish passed as a trim ("se le dañó", "x $12,000"), and so did the next car in the ad.
  Test word lists with real phrases, and give up when a text names two cars. PR #29.
- An ad with "LE, SE y XSE" got the first trim, and SR 5 was read as SR. Read the whole list and
  every spelling before you choose one. PR #29.
- "SEL Sport" was a Sport in a title and not in a description, because each had its own rule. Read
  both with the same code. PR #29.
- "LE y SE disponibles" got LE, because a second trim we weren't sure of was dropped. When a check
  can't tell, the answer is unknown, not what was found before it. PR #29.
- A price adjusted far past the mileage of its ads put a Corvette at $42, with only a note beside it.
  Show no number outside what the data covers. PR #31.
- An ad naming both the Outlander and the Outlander Sport has no trim, so it was priced as the bigger
  one. A blank can mean "none named" or "can't tell", so ask which before you use it. PR #31.
- Towns, titles, and seller names had broken accents ("BayamÃ³n") for a week. The site says
  windows-1252 and sends UTF-8 in the same page. Check the encoding in every text field. PR #32.
- The site files the Bronco Sport under Bronco, so one fair price mixed two cars, one asking about
  half. Half of the ads don't say which one they sell. Before you group ads by the site's model
  name, look for two groups of prices in it. PR #33.
- A blocked update would have started again at every sign-in, because only a whole one was written
  down. Save each try before its first request, and make the next one wait. PR #34.
- Tests used a made-up result, so deleting the line that marks a recheck as finished broke none of
  them. Test the real code that sets a value, not only the code that reads it. PR #34.
- The US comparison put coupe GLC and GLE ads and the three-row Grand Cherokee L against the plain
  SUV, and some showed 90% more. Read the biggest gaps by hand, and leave out another body. PR #35.
- A title said Carrera S and its description Carrera 4S, and the title was believed. When an ad
  names two versions, the answer is unknown. PR #35.
- "Híbrido" and "Diésel" were not read, so hybrids and diesels were priced as gas cars. Strip
  accents before matching Spanish words, and test them with accents. PR #35.
- A download that stopped, even on a refused key, became the newest month and replaced the whole
  one before it. Mark what finished, and use only that. PR #35.
- A new download loop stopped raising on a body cut short, so a dropped connection was never tried
  again. When you replace a library call, test the failures it used to report. PR #35.
- The date of the US prices came from a file's time, which a copy or a second run changes. Write a
  date down inside the file when it happens. PR #53.
- A price drop that the ads couldn't show went out as $0 a year, because the remark that said so was
  ignored. Carry "can't tell" to the end as missing. PR #53.
- One odd model name or year would have stopped every upload. Leave out the odd one, name it, and send
  the rest. PR #53.
- An owner whose ads listed different phones counted as several sellers, so a margin could come out too
  narrow. Link ads that share any phone before you count sellers. Issue #48.
- The gap "if they were 2WD" and "if they were 4WD" came from different ads, and sometimes from none
  that didn't say it. To see if one thing matters, change only that thing on the same ads, and count
  them. PR #57.
- A results page with one ad listed twice, or only ads without a price, was refused, and the rest of
  that search was skipped. Most big makes were never read whole. When a check refuses real pages, look
  at those pages, and count places, not different ads. PR #59.
