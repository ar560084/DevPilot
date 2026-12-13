"""Reviewer: turns analysis, tests, risk and fixes into a GitHub-style PR review."""
from __future__ import annotations

from .risk_model import LABELS

SEV = {"critical": "🔴 Critical", "high": "🟠 High", "medium": "🟡 Medium", "low": "⚪ Low"}


def verdict(findings, run, risk) -> str:
    if run.failed or any(f.severity == "critical" for f in findings):
        return "Request changes"
    if any(f.severity == "high" for f in findings) or risk >= 0.4:
        return "Needs attention"
    return "Approve with comments" if findings else "Approve"


def untested(cov) -> list[str]:
    return [f"`{p}` lines {', '.join(map(str, d['missed']))}" for p, d in cov["files"].items() if d["missed"]]


def review_markdown(pr, findings, run, cov, risk, drivers, fixes, findings2, run2, risk2, model, v, v2) -> str:
    ok = [f for f in fixes if f.accepted]
    L = [
        f"## DevPilot review · {pr.title}",
        f"**Verdict: {v}** · incident risk **{risk:.0%}** · tests {run.passed}/{run.total} · diff coverage {cov['pct']:.0%}",
        "",
        f"DevPilot applied **{len(ok)} verified fixes** on `devpilot/autofix`. With them: **{v2}**, "
        f"risk {risk:.0%} → **{risk2:.0%}**, tests {run2.passed}/{run2.total} passing.",
        "",
        "### Why this PR is risky",
    ]
    L += [f"- {LABELS[d]} (+{p * 100:.0f} pts)" for d, p in drivers[:4]]
    L += ["", "### Inline comments"]
    fixed_keys = {(f.rule, f.file, f.line) for f in ok}
    for f in findings:
        tag = " — ✅ auto-fixed" if (f.rule, f.file, f.line) in fixed_keys else ""
        L.append(f"- **{SEV[f.severity]}** `{f.file}:{f.line}` · {f.rule}{' · ' + f.cwe if f.cwe else ''}{tag}  \n  {f.message}")
    if run.failures:
        L += ["", "### Failing tests"]
        L += [f"- `{x['test']}`: {x['message']}" for x in run.failures]
    gaps = untested(cov)
    if gaps:
        L += ["", "### Untested new code"]
        L += [f"- {g}" for g in gaps]
    L += ["", "### Still needs a human"]
    left = [f for f in findings2]
    if left:
        L += [f"- `{f.file}:{f.line}` {f.message}" for f in left]
    if any("S04" in f.rule for f in ok):
        L.append("- Rotate the leaked payment API key: removing it from code does not remove it from git history.")
    if gaps:
        L.append("- Add tests for the untested lines above.")
    L += ["", f"_DevPilot · AST analysis · {run.total} tests run · merge-risk model holdout AUC {model.auc}_"]
    return "\n".join(L)
