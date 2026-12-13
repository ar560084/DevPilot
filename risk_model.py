"""Merge-risk model: probability that a PR causes a production incident or revert.

Trained here on a synthetic history of 3,000 PRs (generated from a known process
so accuracy can be checked on a holdout). In production, train it on your own
merged PRs labelled by reverts / incident links."""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

FEATURES = ["lines_added", "files_changed", "max_complexity", "diff_coverage", "critical_findings",
            "high_findings", "failing_tests", "author_prior_commits", "hotspot_fixes"]
LABELS = {
    "lines_added": "Size of change", "files_changed": "Files touched", "max_complexity": "Complex new code",
    "diff_coverage": "Untested new lines", "critical_findings": "Critical security findings",
    "high_findings": "High-severity findings", "failing_tests": "Failing tests",
    "author_prior_commits": "Author new to this codebase", "hotspot_fixes": "Touches bug-prone files",
}


def _history(n=3000, seed=5):
    r = np.random.default_rng(seed)
    X = np.column_stack([
        r.lognormal(4, 1, n), r.integers(1, 15, n), r.integers(1, 18, n), r.beta(4, 2, n),
        r.poisson(0.25, n), r.poisson(0.5, n), r.poisson(0.2, n), r.integers(0, 300, n), r.integers(0, 8, n),
    ]).astype(float)
    logit = (-3.0 + 0.25 * np.log1p(X[:, 0]) + 0.05 * X[:, 1] + 0.09 * X[:, 2] - 2.2 * X[:, 3]
             + 1.5 * X[:, 4] + 0.6 * X[:, 5] + 1.3 * X[:, 6] - 0.9 * np.log1p(X[:, 7]) / 5.7 + 0.18 * X[:, 8])
    y = (r.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return X, y


class RiskModel:
    def __init__(self, seed=5):
        X, y = _history(seed=seed)
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=seed, stratify=y)
        self.m = GradientBoostingClassifier(n_estimators=300, max_depth=3, learning_rate=0.05, random_state=seed).fit(Xtr, ytr)
        self.auc = round(float(roc_auc_score(yte, self.m.predict_proba(Xte)[:, 1])), 3)
        self.n = len(X)
        self.base_rate = float(y.mean())
        # "Clean PR" reference point for attributions
        self.ref = np.array([60, 3, 4, 0.9, 0, 0, 0, 120, 1], dtype=float)

    def predict(self, feats: dict) -> tuple[float, list[tuple[str, float]]]:
        x = np.array([feats[f] for f in FEATURES], dtype=float)
        p = float(self.m.predict_proba(x[None])[0, 1])
        contrib = []
        for i, f in enumerate(FEATURES):
            x2 = x.copy()
            x2[i] = self.ref[i]
            d = p - float(self.m.predict_proba(x2[None])[0, 1])
            if d > 0.01:
                contrib.append((f, d))
        return p, sorted(contrib, key=lambda c: -c[1])


def pr_features(pr, findings, funcs, run, cov) -> dict:
    max_cc = max([f["complexity"] for fs in funcs.values() for f in fs.values() if f["in_diff"]] or [1])
    return {
        "lines_added": pr.additions,
        "files_changed": len(pr.files),
        "max_complexity": max_cc,
        "diff_coverage": cov["pct"],
        "critical_findings": sum(f.severity == "critical" for f in findings),
        "high_findings": sum(f.severity == "high" for f in findings),
        "failing_tests": run.failed,
        "author_prior_commits": pr.author_prior_commits,
        "hotspot_fixes": max([pr.fix_commits.get(p, 0) for p in pr.files] or [0]),
    }
