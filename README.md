# PR car market

Tracks used car listings in Puerto Rico over time, to show what a fair price looks like for a
model and year. Personal project, in progress.

- What we're building and in what order: [docs/spec.md](docs/spec.md)
- How agents work in this repo: [AGENTS.md](AGENTS.md)

## Set up

Needs [uv](https://docs.astral.sh/uv/), `git`, `gh`, `jq`, `make` and
[gitleaks](https://github.com/gitleaks/gitleaks).

```bash
uv sync
uvx pre-commit install
make check
```

## Collect ads

`car-market daily` saves and loads the new ads since the last run. Only a person runs it, and it
does nothing without its live option. Don't start it while another `daily`, `scrape`, or `recheck`
is running.

`car-market recheck` looks for new prices and removed ads, and saves up to 2,000 older ads a run
(`--old-ads`). It opens 3,000 ads at most. Run it about once a week, with the same care.

If the daily run stops at the same ad every day, pass that ad with `--start` and the id after it.

## Look at the data

```bash
uv run car-market load   # saved pages into data/market.db
make notebook            # tables and charts, in the browser
```

`make notebook` saves the notebook without its results. If another editor saves them, `make check`
fails, because this repo is public.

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
