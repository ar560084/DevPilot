"""Static analysis on the Python AST: security, correctness and maintainability rules.
Each finding is tied to an exact line so the reviewer can comment inline and the
fix agent can patch it."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Finding:
    rule: str
    category: str      # security | bug | maintainability
    severity: str      # critical | high | medium | low
    file: str
    line: int
    message: str
    cwe: str = ""
    fixable: bool = False
    in_diff: bool = True
    symbol: str = ""


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
SECRET_RX = re.compile(r"(sk_live_|AKIA[0-9A-Z]{12}|ghp_[A-Za-z0-9]{20}|xox[bp]-)")
SECRET_NAME = re.compile(r"(api_?key|secret|token|password)", re.I)


def _complexity(fn: ast.AST) -> int:
    """McCabe cyclomatic complexity."""
    c = 1
    for n in ast.walk(fn):
        if isinstance(n, (ast.If, ast.For, ast.While, ast.IfExp, ast.ExceptHandler, ast.With, ast.Assert, ast.comprehension)):
            c += 1
        elif isinstance(n, ast.BoolOp):
            c += len(n.values) - 1
    return c


def _max_nesting(node, depth=0) -> int:
    best = depth
    for ch in ast.iter_child_nodes(node):
        d = depth + 1 if isinstance(ch, (ast.If, ast.For, ast.While, ast.Try, ast.With)) else depth
        best = max(best, _max_nesting(ch, d))
    return best


def analyze_file(path: Path, rel: str, diff_lines: set[int]) -> tuple[list[Finding], dict]:
    src = path.read_text()
    tree = ast.parse(src)
    out: list[Finding] = []
    funcs = {}

    def add(rule, cat, sev, node, msg, cwe="", fixable=False, symbol=""):
        out.append(Finding(rule, cat, sev, rel, node.lineno, msg, cwe, fixable, node.lineno in diff_lines, symbol))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fname = ast.unparse(node.func)
            if fname in ("eval", "exec"):
                add("DP-S01", "security", "critical", node,
                    f"`{fname}()` on input lets a discount code execute arbitrary Python (remote code execution).",
                    "CWE-95", fixable=True)
            if fname.endswith(".execute") and node.args and isinstance(node.args[0], ast.JoinedStr):
                add("DP-S02", "security", "critical", node,
                    "SQL built with an f-string: user input is interpolated into the query (SQL injection).",
                    "CWE-89", fixable=True)
            if fname.startswith("subprocess.") and any(k.arg == "shell" and getattr(k.value, "value", False) is True for k in node.keywords):
                add("DP-S03", "security", "high", node,
                    "`shell=True` with an interpolated string allows shell command injection via the filename.",
                    "CWE-78", fixable=True)
            if fname in ("pickle.loads", "yaml.load"):
                add("DP-S05", "security", "high", node, f"`{fname}` deserializes untrusted data.", "CWE-502")
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            names = [ast.unparse(t) for t in node.targets]
            if SECRET_RX.search(node.value.value) or (any(SECRET_NAME.search(n) for n in names) and len(node.value.value) > 12):
                add("DP-S04", "security", "critical", node,
                    f"Hard-coded credential in `{names[0]}` is now in git history. Rotate it and load from the environment.",
                    "CWE-798", fixable=True, symbol=names[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.args.defaults + node.args.kw_defaults:
                if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                    add("DP-B01", "bug", "high", node,
                        f"`{node.name}()` uses a mutable default argument; state leaks between calls.",
                        "CWE-1188", fixable=True, symbol=node.name)
            cc, nest = _complexity(node), _max_nesting(node)
            funcs[node.name] = {"line": node.lineno, "complexity": cc, "nesting": nest,
                                "length": node.end_lineno - node.lineno + 1,
                                "in_diff": bool(set(range(node.lineno, node.end_lineno + 1)) & diff_lines)}
            if cc >= 10:
                add("DP-M01", "maintainability", "medium", node,
                    f"`{node.name}()` has cyclomatic complexity {cc} and nesting depth {nest}; split it into rule functions.",
                    symbol=node.name)
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            add("DP-B02", "bug", "medium", node,
                "Bare `except:` swallows every error, including KeyboardInterrupt, and hides real failures.",
                "CWE-396", fixable=True)
        elif isinstance(node, ast.Compare):
            for op, comp in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant) and comp.value is None:
                    add("DP-B03", "bug", "low", node, "Compare to `None` with `is` / `is not`, not `==`.", fixable=True)
    return out, funcs


def analyze(pr) -> tuple[list[Finding], dict]:
    findings, funcs = [], {}
    for rel, lines in pr.files.items():
        if not rel.endswith(".py"):
            continue
        f, fn = analyze_file(pr.workdir / rel, rel, lines)
        findings += [x for x in f if x.in_diff]
        funcs[rel] = fn
    findings.sort(key=lambda x: (SEVERITY_ORDER[x.severity], x.file, x.line))
    return findings, funcs
