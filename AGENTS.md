# AGENTS.md

`pr-car-market` collects used car listings from clasificadosonline.com and turns them into
market stats. The plan is in `docs/spec.md`. This repo is public.

## Commands

| Task | Command |
|---|---|
| Install | `uv sync` |
| Everything CI runs | `make check` |
| Fix formatting | `make format` |
| One test | `uv run pytest tests/test_cli.py -k name` |

CI runs `make check` and nothing else. Never add a CI step that `make check` doesn't run.

## Rules

1. For a behavior change, write a test that fails before the change.
2. Never weaken a test, check, or threshold to make code pass.
3. One issue per branch. Change one thing at a time.
4. Prove it by running it, and paste the real output.
5. Make failures visible. A field that can't be parsed is an error or an explicit null, never
   a guess.
6. Parsing and stats are plain code. No model calls in the pipeline.

## Hard limits

- **Agents never request pages from the site.** Its robots.txt bans AI crawlers. Work from the
  pages in `tests/fixtures/` and the ones the human saved in `data/`. Only the human runs `--live`.
- **No scraped data in Git.** `data/` is never committed. Pages in `tests/fixtures/` are made up
  and copy the structure of real ones.
- **Never push to `main` and never merge.** The human merges.

## How to work here

- Any agent can work in this repo: Claude Code, Codex, or Antigravity. Shared rules go in this
  file, shared skills in `.agents/skills/`. Never put a rule in one agent's folder only.
- Ship with the `ship-pr` skill. It never merges.
- `.agents/hooks/guard.py` blocks some commands. If it blocks you, follow its message. Don't look
  for a way around it.
- Usage is tight. Start with the cheapest model that can do the job, step up once, then stop and
  ask. No parallel subagents unless the user says so.
- Never read a saved page whole. Use `grep` or `head`.

## Risk tiers

- **Low:** docs, copy, tests only, small isolated fixes.
- **Medium:** normal features.
- **High:** request rate or crawl rules, personal data, database migrations, deleting data,
  CI files, dependency changes, or more than 400 changed lines or 8 files (`uv.lock` excluded).

## Past bugs

Read `docs/past-bugs.md` before you start. When review, CI, or real use finds a real bug, add
one line there: what went wrong, the rule that prevents it, and the PR.
