"""Block the few commands an agent must never run here. Shared by every agent.

Claude Code and Codex stop a command when this exits 2 with the reason on stderr.
Antigravity ignores exit codes and reads a JSON decision from stdout.

This is a seatbelt, not a wall: a determined command can hide from it (`bash -c "..."`).
The real lock on `main` is the GitHub ruleset described in the README.
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import PurePath
from typing import Any

SITE = "clasificadosonline.com"
FETCHERS = {"curl", "wget", "http", "https", "xh"}
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree"}
PUSH_OPTIONS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack"}


def split_commands(command: str) -> list[list[str]]:
    """Split a shell line into simple commands, respecting quotes."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    commands: list[list[str]] = [[]]
    for token in lexer:
        if token and set(token) <= set(";&|()"):
            commands.append([])
        else:
            commands[-1].append(token)
    return [words for words in commands if words]


def check_push(args: list[str], branch: str) -> str | None:
    refs: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in PUSH_OPTIONS_WITH_VALUE:
            skip = True
        elif arg.startswith("--force") or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", arg):
            return "Force pushes are blocked. Push a new commit instead."
        elif arg in {"--all", "--mirror"}:
            return "Pushing every branch is blocked. Push your feature branch."
        elif not arg.startswith("-"):
            refs.append(arg)
    refspecs = refs[1:]
    if any(ref.startswith("+") for ref in refspecs):
        return "Force pushes are blocked. Push a new commit instead."
    targets = [ref.split(":")[-1].removeprefix("refs/heads/") for ref in refspecs] or ["HEAD"]
    if "main" in targets or (branch == "main" and "HEAD" in targets):
        return "Pushing to main is blocked. Use a branch and /ship-pr."
    return None


def check_command(command: str, branch: str) -> str | None:
    try:
        commands = split_commands(command)
    except ValueError:
        return None  # Not parseable here; permissions and the GitHub ruleset still apply.
    for words in commands:
        while words and re.fullmatch(r"\w+=.*", words[0]):
            words = words[1:]
        if not words:
            continue
        program = PurePath(words[0]).name
        args = words[1:]
        if program == "git":
            while args and args[0].startswith("-"):
                args = args[2:] if args[0] in GIT_OPTIONS_WITH_VALUE else args[1:]
            if args and args[0] == "push" and (reason := check_push(args[1:], branch)):
                return reason
        if program == "gh" and (args[:2] == ["pr", "merge"] or any("/merge" in a for a in args)):
            return "Only the human merges. Hand over the pinned merge command."
        if program in FETCHERS and SITE in " ".join(args):
            return (
                "Agents don't request pages from the site. Use the saved pages in tests/fixtures."
            )
        if "car-market" in " ".join(words) and "--live" in words:
            return "Only the human runs live scrapes. Ask them to run it."
        if any(PurePath(word).name == ".env" for word in words):
            return "The .env file is off limits. Ask if a value seems to be missing."
    return None


def current_branch(folder: str) -> str:
    result = subprocess.run(
        ["git", "-C", folder, "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip()


def check_event(tool: str, tool_input: dict[str, Any], folder: str) -> str | None:
    if tool in {"Bash", "run_command"}:
        command = tool_input.get("command") or tool_input.get("CommandLine") or ""
        return check_command(str(command), current_branch(folder))
    urls = [str(value) for key, value in tool_input.items() if key.lower() == "url"]
    if any(SITE in url for url in urls):
        return "Agents don't request pages from the site. Use the saved pages in tests/fixtures."
    return None


def main() -> int:
    event: dict[str, Any] = json.load(sys.stdin)
    folder = event.get("cwd") or next(iter(event.get("workspacePaths", [])), ".")
    if "toolCall" in event:  # Antigravity
        call = event["toolCall"]
        reason = check_event(call.get("name", ""), call.get("args", {}), folder)
        decision = {"decision": "deny", "reason": reason} if reason else {"decision": "allow"}
        print(json.dumps(decision))
        return 0
    reason = check_event(event.get("tool_name", ""), event.get("tool_input", {}), folder)
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
