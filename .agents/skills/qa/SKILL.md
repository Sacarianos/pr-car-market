---
name: qa
description: Run the changed behavior the way a user would and report what happened, with proof. Used by ship-pr, or when asked to QA a branch.
---

# qa

Tests show the code matches the tests. This shows the command does what the issue asked.

1. Read the issue's acceptance criteria and the diff. List the behaviors that changed.
2. For each one, write the command to run and the exact result that counts as a pass, before
   running it.
3. Run each command on fixtures in a temp folder. Save stdout, stderr, and the exit code in
   `.scratch/qa/`.
4. Try one bad input for each: an empty page, a missing field, a wrong id.
5. Always run `uv run car-market --version`.

Never pass `--live` and never use the network. If something can only be proven live, mark it
UNTESTED and give the human the exact command.

Report a table: behavior, command, result (PASS, FAIL, UNTESTED), proof file. No proof, no pass.
Report failures as you found them.
