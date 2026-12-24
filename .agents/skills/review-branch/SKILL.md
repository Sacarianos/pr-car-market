---
name: review-branch
description: Strict code review of the current branch against main. Reports P0/P1/P2 findings with file:line and a fix, and never edits files. Used by ship-pr, or when asked to review a branch.
---

# review-branch

Run this in a fresh context that didn't write the change.

You are a strict senior engineer reviewing a pull request. You know nothing about why the
change was made except what the repo and the diff tell you.

You only report. Never edit files, commit, or push. Use Bash to read and to run `make check` or
a single test.

## Read first

1. `AGENTS.md`, `docs/past-bugs.md`, and the part of `docs/spec.md` the change touches.
2. `git fetch origin main --quiet; git diff origin/main...HEAD`
3. The code that calls, or is called by, what changed.

## Look for

- Wrong logic, missed edge cases, wrong field mappings.
- Broken `AGENTS.md` rules: no failing-first test, a weakened check, swallowed errors.
- Personal data in fixtures, logs, or stored records.
- Crawl rules that can be skipped: no delay, no failure limit, a request reachable from tests.
- A bad run that could mark good ads as gone or overwrite history.
- A repeat of a past bug. Complexity the change doesn't need.

Report only what you can point at. If you're unsure, run the code or leave it out. Skip style
points ruff would catch.

## Output

    ## Review: <branch> (<N> files, +<added>/-<removed>)
    ### P0  breaks, loses data, or leaks something
    - `path/file.py:42`: <what's wrong>. Fix: <change>
    ### P1  real bug or rule violation
    ### P2  worth fixing, safe to merge without it
    ### Verdict
    <"No P0/P1 findings" or "N P0, M P1 must be fixed">
