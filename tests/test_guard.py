"""The guard runs the way each agent runs it.

Claude Code and Codex: exit 2 blocks. Antigravity: a JSON decision on stdout blocks.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
GUARD = ROOT / ".agents" / "hooks" / "guard.py"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "feature", str(tmp_path)], check=True)
    return tmp_path


def run(repo: Path, tool: str, **tool_input: str) -> int:
    event = json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": str(repo)})
    return subprocess.run(
        [sys.executable, str(GUARD)], input=event, text=True, cwd=repo, capture_output=True
    ).returncode


def antigravity(repo: Path, tool: str, **args: str) -> str:
    event = {"workspacePaths": [str(repo)], "toolCall": {"name": tool, "args": args}}
    result = subprocess.run(
        [sys.executable, str(GUARD)], input=json.dumps(event), text=True, capture_output=True
    )
    assert result.returncode == 0
    return json.loads(result.stdout)["decision"]


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git push origin feature:main",
        "git push origin HEAD:refs/heads/main",
        "git -C . push origin main",
        "make check && git push origin main",
        "git push --force",
        "git push -uf origin feature",
        "git push origin feature --force-with-lease",
        "git push origin +feature",
        "git push --all origin",
        "gh pr merge 3 --squash",
        "gh api -X PUT repos/me/app/pulls/3/merge",
        "curl -s https://www.clasificadosonline.com/Transportation.asp",
        "uv run car-market scrape --live",
        "uv run car-market daily --live",
        "cat .env",
        "cat ./config/.env",
    ],
)
def test_blocks(repo: Path, command: str) -> None:
    assert run(repo, "Bash", command=command) == 2
    assert antigravity(repo, "run_command", CommandLine=command) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git push -u origin HEAD",
        "git push origin feature",
        "git push origin fix-main-page",
        "git commit -m 'explain why git push origin main is blocked'",
        "gh pr create --title 'Add parser' --body-file .scratch/pr.md",
        "grep -rn clasificadosonline.com src",
        "cat .env.example",
        "make check",
    ],
)
def test_allows(repo: Path, command: str) -> None:
    assert run(repo, "Bash", command=command) == 0
    assert antigravity(repo, "run_command", CommandLine=command) == "allow"


def test_blocks_plain_push_on_main(repo: Path) -> None:
    subprocess.run(["git", "checkout", "-q", "-b", "main"], cwd=repo, check=True)
    assert run(repo, "Bash", command="git push") == 2
    assert run(repo, "Bash", command="git push -u origin HEAD") == 2
    assert antigravity(repo, "run_command", CommandLine="git push") == "deny"


def test_blocks_fetching_the_site(repo: Path) -> None:
    assert run(repo, "WebFetch", url="https://www.clasificadosonline.com/x.asp") == 2
    assert run(repo, "WebFetch", url="https://docs.python.org/3/") == 0
    assert antigravity(repo, "read_url", Url="https://www.clasificadosonline.com/") == "deny"


@pytest.mark.parametrize("start_in", [".", ".agents"])
def test_antigravity_config_finds_the_guard(repo: Path, start_in: str) -> None:
    """Docs disagree on which folder Antigravity starts hooks in, so both must work."""
    shutil.copytree(ROOT / ".agents", repo / ".agents")
    config = json.loads((ROOT / ".agents" / "hooks.json").read_text())
    command = config["guard"]["PreToolUse"][0]["hooks"][0]["command"]
    call = {"name": "run_command", "args": {"CommandLine": "gh pr merge 1"}}
    event = json.dumps({"workspacePaths": [str(repo)], "toolCall": call})
    result = subprocess.run(
        ["sh", "-c", command], input=event, text=True, cwd=repo / start_in, capture_output=True
    )
    assert json.loads(result.stdout)["decision"] == "deny"


def test_codex_config_finds_the_guard(repo: Path) -> None:
    shutil.copytree(ROOT / ".agents", repo / ".agents")
    config = json.loads((ROOT / ".codex" / "hooks.json").read_text())
    command = config["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    event = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 1"}})
    result = subprocess.run(
        ["sh", "-c", command], input=event, text=True, cwd=repo, capture_output=True
    )
    assert result.returncode == 2


def test_claude_sees_every_shared_skill() -> None:
    shared = sorted(p.parent.name for p in (ROOT / ".agents" / "skills").glob("*/SKILL.md"))
    claude = sorted(p.parent.name for p in (ROOT / ".claude" / "skills").glob("*/SKILL.md"))
    assert claude == shared
