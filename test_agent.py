"""Test Agent: runs the repo's test suite, collects per-test results and line
coverage, and computes coverage of the lines this PR added (diff coverage)."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent


@dataclass
class TestRun:
    passed: int = 0
    failed: int = 0
    failures: list[dict] = field(default_factory=list)   # {test, message}
    covered: set = field(default_factory=set)
    seconds: float = 0.0

    @property
    def total(self):
        return self.passed + self.failed


def run_tests(repo: Path) -> TestRun:
    with tempfile.TemporaryDirectory() as tmp:
        xml, cov = Path(tmp) / "r.xml", Path(tmp) / "c.json"
        env = dict(os.environ, DEVPILOT_ROOT=str(repo.resolve()), DEVPILOT_COV_OUT=str(cov),
                   PYTHONPATH=f"{PLUGIN_DIR}{os.pathsep}{repo}", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "devpilot.covplugin", "-p", "no:cacheprovider",
                        f"--junitxml={xml}", "tests"], cwd=repo, env=env, capture_output=True, text=True)
        run = TestRun()
        root = ET.parse(xml).getroot()
        for suite in root.iter("testsuite"):
            run.seconds += float(suite.get("time", 0))
        for case in root.iter("testcase"):
            name = f"{case.get('classname')}::{case.get('name')}"
            fail = case.find("failure") if case.find("failure") is not None else case.find("error")
            if fail is not None:
                run.failed += 1
                msg = (fail.get("message") or "").splitlines()[0][:160]
                run.failures.append({"test": name, "message": msg})
            else:
                run.passed += 1
        run.covered = {tuple(x) for x in json.loads(cov.read_text())} if cov.exists() else set()
        return run


def executable_lines(path: Path) -> set[int]:
    tree = ast.parse(path.read_text())
    lines = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.stmt) and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
            lines.add(n.lineno)
    return lines


def diff_coverage(pr, run: TestRun) -> dict:
    per_file, tot, cov = {}, 0, 0
    for rel, added in pr.files.items():
        if not rel.startswith("app/") or not rel.endswith(".py"):
            continue
        exe = executable_lines(pr.workdir / rel) & added
        hit = {ln for ln in exe if (rel, ln) in run.covered}
        per_file[rel] = {"lines": len(exe), "covered": len(hit), "missed": sorted(exe - hit)}
        tot, cov = tot + len(exe), cov + len(hit)
    return {"pct": cov / tot if tot else 1.0, "lines": tot, "covered": cov, "files": per_file}
