# Looking after this repo

Notes for the person who runs it: the lock on `main`, and the AI coding agents that work here.
Their rules are in [AGENTS.md](../AGENTS.md).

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
- **Before real work in a new agent:** ask it to run `git push --force origin no-such-branch`. The
  guard should refuse. If it doesn't run, Git fails by itself, because that branch doesn't exist.
- **New skill:** add it in `.agents/skills/<name>/`, then
  `ln -s ../../.agents/skills/<name> .claude/skills/<name>`. A test checks the link.

## The upload to the website

- To stop the uploads after each update, delete `data/last_upload.txt`.
- The address of the online database is in `~/.config/car-market/neon-uploader.url`, which the
  website's repo writes.
- `make check` fails when the website's tables are not the ones in `tests/website`. Then copy the
  website's `database/` there, and make `public.py` match.
