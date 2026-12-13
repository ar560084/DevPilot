"""Reads a pull request straight from git: changed files, added lines, author
history and per-file churn / bug-fix hotspots."""
from __future__ import annotations

import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path


def git(repo: Path, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@dataclass
class PullRequest:
    repo: Path
    base: str
    head: str
    author: str
    title: str
    files: dict[str, set[int]] = field(default_factory=dict)   # path -> added line numbers (head side)
    additions: int = 0
    deletions: int = 0
    author_prior_commits: int = 0
    churn: dict[str, int] = field(default_factory=dict)          # commits touching file on base
    fix_commits: dict[str, int] = field(default_factory=dict)    # "fix:" commits touching file on base
    diff_text: str = ""
    root: Path | None = None   # working tree checked out at `head` (defaults to repo)

    @property
    def workdir(self) -> Path:
        return self.root or self.repo


def load_pr(repo: Path, base: str = "main", head: str = "feature/discount-codes", root: Path | None = None) -> PullRequest:
    mb = git(repo, "merge-base", base, head).strip()
    author, title = git(repo, "log", "-1", "--format=%an%x1f%s", head).strip().split("\x1f")
    pr = PullRequest(repo, base, head, author, title, root=root)
    pr.diff_text = git(repo, "diff", "--unified=0", mb, head)

    current = None
    for line in pr.diff_text.splitlines():
        if line.startswith("+++ "):
            current = None if line.endswith("/dev/null") else line[6:]
            if current:
                pr.files[current] = set()
        elif line.startswith("@@") and current:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            start, count = int(m.group(1)), int(m.group(2) or 1)
            pr.files[current].update(range(start, start + count))
        elif line.startswith("+") and not line.startswith("+++"):
            pr.additions += 1
        elif line.startswith("-") and not line.startswith("---"):
            pr.deletions += 1

    pr.author_prior_commits = int(git(repo, "rev-list", "--count", f"--author={author}", mb).strip() or 0)
    log = git(repo, "log", "--format=@@%s", "--name-only", mb)
    churn, fixes = Counter(), Counter()
    subject = ""
    for line in log.splitlines():
        if line.startswith("@@"):
            subject = line[2:]
        elif line.strip():
            churn[line] += 1
            if subject.lower().startswith("fix"):
                fixes[line] += 1
    pr.churn, pr.fix_commits = dict(churn), dict(fixes)
    return pr
