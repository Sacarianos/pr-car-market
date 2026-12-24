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

(none yet)
