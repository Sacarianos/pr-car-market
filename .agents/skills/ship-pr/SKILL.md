---
name: ship-pr
description: Ship the current branch as a pull request - rebase, checks, review sized to the risk, PR with real evidence, CI, QA, merge. Use for "/ship-pr", "ship this", or "open the PR".
---

# ship-pr

Run the steps in order. If one can't run, say why in the PR. Save each
command's real output in `.scratch/`: the PR quotes it.

## 1. Rebase

On `main`, stop and ask for a branch name. Commit work that belongs to this change and leave the
rest. `git fetch origin && git rebase origin/main`. Stop on a conflict that isn't obvious.

## 2. Check

Run `make check`. Fix the cause, never the check. After 2 failed attempts, stop and report.

## 3. Pick the risk tier

Measure it: `git diff --shortstat origin/main...HEAD -- . ':!uv.lock'` and
`git diff --name-only origin/main...HEAD`. Use the tiers in `AGENTS.md`. If in doubt, go up one.

## 4. Review by tier

| Tier | Review |
|---|---|
| Low | Read your own diff once |
| Medium | Reviewer on a mid-size model |
| High | Reviewer on the strongest model, then blast radius, then No Mistakes |

- **Reviewer:** a subagent with fresh context that follows `.agents/skills/review-branch/SKILL.md`.
  In Claude Code that is the `reviewer` agent. No subagents available: stop and ask the human to
  run the skill in a new thread. Give it the branch name and nothing else. Fix every P0 and P1, run `make check`,
  then run it once more. Fix what that finds too, and list it in the PR. Stop only for a P0 or P1
  you can't fix.
- **Blast radius:** follow the `blast-radius` skill. Not installed: name the one
  fact that makes this change safe, and prove it by running code.
- **No Mistakes:** write the intent to `.scratch/intent.md`, then
  `no-mistakes axi run --intent-file .scratch/intent.md --skip push,pr,ci --wait 9m`. Not
  installed: write "not run" in the PR.

## 5. QA

Follow `.agents/skills/qa/SKILL.md`. Skip it for docs-only changes.

## 6. Open the PR

Fill in `.github/pull_request_template.md`. Paste real output: the test that failed first, the
passing run, the `make check` ending, the review verdict, and the QA table. Plain words. Link the
issue with `Closes #N`.

`git push -u origin HEAD`, then `gh pr create --base main --title "..." --body-file .scratch/pr.md`

## 7. CI

`gh pr checks <number> --watch --fail-fast`. On failure, read `gh run view <id> --log-failed`, fix
the cause, push. After 2 failed attempts, stop and report.

## 8. Merge and report

Get the SHA with `gh pr view <number> --json headRefOid --jq .headRefOid`. When CI passed on that
commit and nothing is open, merge it:

    gh pr merge <number> --squash --match-head-commit <sha>

Then report:

    PR:        <url>
    Risk tier: <Low|Medium|High>
    Summary:   <one line>
    Look at:   <the one part a human should read closely>
    Merged:    <sha>

The SHA pins the merge to the commit that was reviewed. Any later push makes it fail on purpose.
Never merge with failed or missing checks, and never push to `main`.
