"""Fix Agent: patches fixable findings one at a time on a separate branch, re-runs
the test suite after every patch, and keeps a fix only if it introduces no new
test failure. Each accepted fix becomes its own commit."""
from __future__ import annotations

import ast
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .analyzers import analyze_file
from .git_ingest import git
from .test_agent import run_tests


@dataclass
class FixResult:
    rule: str
    file: str
    line: int
    title: str
    before: str
    after: str
    accepted: bool
    tests_after: str
    commit: str = ""


def _offset(src: str, line: int, col: int) -> int:
    lines = src.splitlines(keepends=True)
    return sum(len(l) for l in lines[: line - 1]) + col


def _replace(src: str, node: ast.AST, text: str) -> str:
    a = _offset(src, node.lineno, node.col_offset)
    b = _offset(src, node.end_lineno, node.end_col_offset)
    return src[:a] + text + src[b:]


def _ensure_import(src: str, module: str) -> str:
    tree = ast.parse(src)
    for n in tree.body:
        if isinstance(n, ast.Import) and any(a.name == module for a in n.names):
            return src
    return f"import {module}\n" + (src if src.startswith(("import", "from")) else "\n" + src)


def _fstring_parts(js: ast.JoinedStr):
    parts = []
    for v in js.values:
        if isinstance(v, ast.Constant):
            parts.append(("lit", v.value))
        else:
            parts.append(("expr", ast.unparse(v.value)))
    return parts


def _find(tree, rule: str, line: int):
    for n in ast.walk(tree):
        if getattr(n, "lineno", None) != line:
            continue
        if rule == "DP-S01" and isinstance(n, ast.Call) and ast.unparse(n.func) in ("eval", "exec"):
            return n
        if rule in ("DP-S02", "DP-S03") and isinstance(n, ast.Call):
            return n
        if rule == "DP-S04" and isinstance(n, ast.Assign):
            return n
        if rule == "DP-B01" and isinstance(n, ast.FunctionDef):
            return n
        if rule == "DP-B02" and isinstance(n, ast.ExceptHandler):
            return n
        if rule == "DP-B03" and isinstance(n, ast.Compare):
            return n
    return None


def transform(src: str, rule: str, line: int) -> tuple[str, str]:
    """Return (new_source, human title)."""
    tree = ast.parse(src)
    n = _find(tree, rule, line)
    if rule == "DP-S01":
        new = _replace(src, n.func, "ast.literal_eval")
        return _ensure_import(new, "ast"), "Replace eval() with ast.literal_eval()"
    if rule == "DP-S02":
        js = n.args[0]
        q, params = "", []
        for kind, v in _fstring_parts(js):
            if kind == "lit":
                q += v
            else:
                q += "?"
                params.append(v)
        return _replace(src, js, f'{q!r}, ({", ".join(params)},)'.replace("'", '"', 2)), "Parameterise SQL query"
    if rule == "DP-S03":
        js = n.args[0]
        template, exprs = "", []
        for kind, v in _fstring_parts(js):
            if kind == "lit":
                template += v
            else:
                template += f"\x00{len(exprs)}\x00"
                exprs.append(v)
        argv = []
        for tok in shlex.split(template):
            if "\x00" in tok:
                bits = tok.split("\x00")
                inner = "".join(b if i % 2 == 0 else "{" + exprs[int(b)] + "}" for i, b in enumerate(bits))
                argv.append(f'f"{inner}"')
            else:
                argv.append(f'"{tok}"')
        call = f"{ast.unparse(n.func)}([{', '.join(argv)}], check=True)"
        return _replace(src, n, call), "Remove shell=True; pass an argument list"
    if rule == "DP-S04":
        name = ast.unparse(n.targets[0])
        new = _replace(src, n.value, f'os.environ.get("{name}", "")')
        return _ensure_import(new, "os"), f"Load {name} from the environment"
    if rule == "DP-B01":
        a = n.args
        defaults_start = len(a.args) - len(a.defaults)
        for i, d in enumerate(a.defaults):
            if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                arg = a.args[defaults_start + i].arg
                empty = ast.unparse(d)
                body0 = n.body[0]
                indent = " " * body0.col_offset
                guard = f"if {arg} is None:\n{indent}    {arg} = {empty}\n{indent}"
                at = _offset(src, body0.lineno, body0.col_offset)
                src = src[:at] + guard + src[at:]
                tree = ast.parse(src)
                fn = _find(tree, "DP-B01", line)
                return _replace(src, fn.args.defaults[i], "None"), f"Mutable default `{arg}=[]` → `{arg}=None`"
    if rule == "DP-B02":
        a = _offset(src, n.lineno, n.col_offset)
        end = src.index(":", a)
        return src[:a] + "except (ValueError, SyntaxError)" + src[end:], "Catch specific exceptions"
    if rule == "DP-B03":
        new = ast.unparse(n).replace("== None", "is None").replace("!= None", "is not None")
        return _replace(src, n, new), "`== None` → `is None`"
    raise ValueError(rule)


def autofix(pr, findings, baseline) -> tuple[list[FixResult], Path, str]:
    wt = pr.repo.parent / "devpilot-autofix"
    subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=pr.repo, capture_output=True)
    shutil.rmtree(wt, ignore_errors=True)
    subprocess.run(["git", "worktree", "prune"], cwd=pr.repo, capture_output=True)
    subprocess.run(["git", "branch", "-D", "devpilot/autofix"], cwd=pr.repo, capture_output=True)
    git(pr.repo, "worktree", "add", "-q", "-b", "devpilot/autofix", str(wt), pr.head)

    known_fail = {f["test"] for f in baseline.failures}
    results: list[FixResult] = []
    todo = [f for f in findings if f.fixable]
    for target in todo:
        rule, rel = target.rule, target.file
        path = wt / rel
        old = path.read_text()
        # Earlier fixes may have shifted lines: re-locate this finding in the current file
        current, _ = analyze_file(path, rel, set(range(1, 10_000)))
        same = [c for c in current if c.rule == rule and c.symbol == target.symbol]
        if not same:
            continue
        line = min(same, key=lambda c: abs(c.line - target.line)).line
        try:
            new, title = transform(old, rule, line)
            ast.parse(new)
        except Exception as exc:  # unparsable result: reject
            results.append(FixResult(rule, rel, target.line, f"Could not patch: {exc}", "", "", False, "n/a"))
            continue
        path.write_text(new)
        run = run_tests(wt)
        now_fail = {f["test"] for f in run.failures}
        ok = now_fail <= known_fail
        status = f"{run.passed}/{run.total} passing"
        if ok:
            known_fail = now_fail
            git(wt, "commit", "-qam", f"devpilot: {title} ({rule}, {rel}:{line})")
            sha = git(wt, "rev-parse", "--short", "HEAD").strip()
            d = git(wt, "show", "--unified=0", "--format=", "HEAD").splitlines()
            before = "\n".join(l[1:] for l in d if l.startswith("-") and not l.startswith("---"))
            after = "\n".join(l[1:] for l in d if l.startswith("+") and not l.startswith("+++") and l[1:].strip())
            results.append(FixResult(rule, rel, target.line, title, before, after, True, status, sha))
        else:
            path.write_text(old)
            results.append(FixResult(rule, rel, target.line, title, old.splitlines()[line - 1].strip(), "", False,
                                     f"rejected: broke {sorted(now_fail - known_fail)}"))
    # Ship a regression test for every security fix, then verify the whole suite
    from .test_gen import generate
    code, names = generate(wt, results)
    tests = {"generated": names, "accepted": False}
    if names:
        tf = wt / "tests" / "test_devpilot_regressions.py"
        tf.write_text(code)
        run = run_tests(wt)
        if not run.failed:
            git(wt, "add", str(tf))
            git(wt, "commit", "-qm", f"devpilot: add {len(names)} security regression tests")
            tests["accepted"] = True
            # Prove the tests have teeth: they must fail on the original PR code
            orig = pr.repo.parent / "devpilot-original"
            shutil.rmtree(orig, ignore_errors=True)
            subprocess.run(["git", "worktree", "prune"], cwd=pr.repo, capture_output=True)
            git(pr.repo, "worktree", "add", "-q", "--detach", str(orig), pr.head)
            (orig / "tests" / tf.name).write_text(code)
            o = run_tests(orig)
            caught = {f["test"].split("::")[-1] for f in o.failures}
            tests["catch_original"] = [n for n in names if n in caught]
            git(pr.repo, "worktree", "remove", "--force", str(orig))
        else:
            tf.unlink()
            tests["failures"] = run.failures
    patch = git(wt, "diff", pr.head, "HEAD")
    return results, wt, patch, tests
