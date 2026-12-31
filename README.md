# PR car market

Tracks used car listings in Puerto Rico over time, to show what a fair price looks like for a
model and year. Personal project, in progress.

- What we're building and in what order: [docs/spec.md](docs/spec.md)
- How agents work in this repo: [AGENTS.md](AGENTS.md)

## Set up

Needs [uv](https://docs.astral.sh/uv/), `git`, `gh`, `jq`, `make`,
[gitleaks](https://github.com/gitleaks/gitleaks) and Postgres (`sudo apt install postgresql`).

```bash
uv sync
uvx pre-commit install
make check
```

## Collect ads

`car-market daily` saves and loads the new ads since the last run. It does nothing without
its live option.

`car-market recheck` looks for new prices and removed ads, and saves up to 2,000 older ads a run
(`--old-ads`). It opens 3,000 ads at most, and needs the live option too.

If the daily run stops at the same ad every day, pass that ad with `--start` and the id after it.

`car-market update` runs both, one after the other. If the daily run has a problem, it leaves the
site alone and skips the recheck. Only one run can go at a time, and a second one says so and stops.

`make schedule` adds a Windows task that runs the update by itself, about twice a week: at 7 PM, 3
days after the last one. If the laptop was off then, it runs when you sign in again, and on battery
it waits until you plug it in. A browser window opens while it works, so don't close it. A
notification says when it is done or why it stopped, and the log is `data/update.log`.

## Look at the data

```bash
uv run car-market load   # saved pages into data/market.db
make notebook            # tables and charts, in the browser
```

`make notebook` saves the notebook without its results. If another editor saves them, `make check`
fails, because this repo is public.

## Compare with the US

```bash
uv run car-market us-prices --live   # this month's US ads from Auto.dev into data/us/
uv run car-market us-gap             # how much more or less each model asks here
```

The download needs a free Auto.dev key in `~/.config/car-market/auto-dev.key`, and makes about 480
of its 1,000 calls a month. Without `--live` it only says how many calls it would make. Answers are
saved, so a second run asks for nothing it already has, and it stops before the last 50 calls.

## Send the numbers to the website

```bash
uv run car-market upload          # works them out into data/upload/, one table a file, to look at
uv run car-market upload --live   # sends them
```

Only the fields of [docs/public-data.md](docs/public-data.md) can go, and never a text that a seller
wrote. The website shows the old numbers until all of the new ones are in. After the first upload by
hand, each `car-market update` uploads its numbers too. To stop that, delete `data/last_upload.txt`.

The address of the online database is in `~/.config/car-market/neon-uploader.url`, which the website's
repo writes. `make check` tests the upload with a Postgres of its own on this computer, and fails when
the website's tables are not the ones in `tests/website`.

## Protect `main`

Do this once, after the first push. On GitHub: **Settings > Rules > Rulesets > New branch
ruleset**. Target the default branch, set it to Active, and turn on:

- Require a pull request before merging (0 approvals, since you work alone)
- Require status checks to pass: `check`
- Block force pushes

The hook in `.agents/hooks/guard.py` stops common mistakes early. This ruleset is the real lock.

## Agents

| | Claude Code | Codex | Antigravity |
|---|---|---|---|
| Rules | `CLAUDE.md`, which imports `AGENTS.md` | `AGENTS.md` | `AGENTS.md` |
| Skills | `.claude/skills` (links) | `.agents/skills` | `.agents/skills` |
| Guard | `.claude/settings.json` | `.codex/hooks.json` | `.agents/hooks.json` |

- **Codex:** trust the project, then approve the guard once with `/hooks`. Until then it doesn't
  run. Codex's own web search can't be hooked.
- **Antigravity:** trust the folder, or the guard doesn't run.
- **Before real work in a new agent:** ask it to run `gh pr merge 999999`. The guard should refuse.
- **New skill:** add it in `.agents/skills/<name>/`, then
  `ln -s ../../.agents/skills/<name> .claude/skills/<name>`. A test checks the link.
