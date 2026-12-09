"""Publish the bot (initiatives/metaculus_bot/bot) to its public repo as one snapshot commit.

triplem is the source of truth; the public repo is what GitHub Actions runs. Only files committed in triplem
are published, and the publish stops if any of them names triplem or Danny, or looks like it holds a secret.

    python -m initiatives.metaculus_bot.publish --message "Describe the change"
    python -m initiatives.metaculus_bot.publish --dry-run
    python -m initiatives.metaculus_bot.publish --clone /path/to/existing/checkout -m "..."
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from core import config
from initiatives.metaculus_bot.monitor import bot_repo

PREFIX = "initiatives/metaculus_bot/bot"
KEEP_IN_TARGET = {".git", ".github/heartbeat"}  # files the public repo owns
PRIVATE_WORDS = re.compile(r"triplem|waveletic|\bdanny\b|notion\.so", re.IGNORECASE)
SECRET_PATTERNS = re.compile(
    r"sk-or-v1-[0-9a-f]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    r"|(?:METACULUS_TOKEN|OPENROUTER_API_KEY|ASKNEWS_SECRET)\s*=\s*['\"]?[A-Za-z0-9_-]{16,}"
)


def git(*args: str, cwd: Path | str | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def tracked_files(root: Path) -> list[str]:
    return [line for line in git("ls-files", "--", PREFIX, cwd=root).splitlines() if line]


def problems(root: Path, files: list[str]) -> list[str]:
    found = []
    for rel in files:
        path = root / rel
        if path.suffix in (".lock",) or not path.is_file():
            continue
        text = path.read_text(errors="ignore")
        for pattern, what in ((PRIVATE_WORDS, "private name"), (SECRET_PATTERNS, "possible secret")):
            m = pattern.search(text)
            if m:
                line = text.count("\n", 0, m.start()) + 1
                found.append(f"{rel}:{line}: {what} ({m.group(0)[:12]}...)")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--message", "-m", default="Update the bot")
    parser.add_argument("--dry-run", action="store_true", help="check and show the diff, push nothing")
    parser.add_argument("--clone", help="use this existing checkout of the public repo instead of a fresh clone")
    args = parser.parse_args(argv)

    root = config.root()
    repo = bot_repo()
    if not repo:
        print("registry has no repo for metaculus_bot", file=sys.stderr)
        return 2
    files = tracked_files(root)
    if not files:
        print(f"nothing committed under {PREFIX}", file=sys.stderr)
        return 2
    bad = problems(root, files)
    if bad:
        print("refusing to publish:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 1

    if args.clone:
        return sync(root, files, Path(args.clone), repo, args.message, args.dry_run)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        git("clone", "--depth", "1", f"https://github.com/{repo}", str(work))
        return sync(root, files, work, repo, args.message, args.dry_run)


def sync(root: Path, files: list[str], work: Path, repo: str, message: str, dry_run: bool) -> int:
    """Make `work` (a checkout of the public repo) match the committed bot tree, then commit and push."""
    heartbeat = git("show", "HEAD:.github/heartbeat", cwd=work) if _has(work, ".github/heartbeat") else None
    for child in work.iterdir():
        if child.name != ".git":
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    for rel in files:
        dest = work / Path(rel).relative_to(PREFIX)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, dest)
    if heartbeat is not None:
        (work / ".github" / "heartbeat").write_text(heartbeat)
    if not _has_commits(work):  # brand-new empty repo: publish onto main
        git("symbolic-ref", "HEAD", "refs/heads/main", cwd=work)
    git("add", "-A", cwd=work)
    status = git("status", "--short", cwd=work)
    if not status.strip():
        print("public repo already matches; nothing to publish")
        return 0
    print(status)
    if dry_run:
        return 0
    git("commit", "-q", "-m", message, cwd=work)
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=work).strip()
    git("-c", "push.negotiate=true", "push", "origin", f"HEAD:{branch}", cwd=work)
    print(f"published to https://github.com/{repo} ({branch})")
    return 0


def _has_commits(work: Path) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=work, capture_output=True).returncode == 0


def _has(work: Path, rel: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", f"HEAD:{rel}"], cwd=work, capture_output=True).returncode == 0


if __name__ == "__main__":
    sys.exit(main())
