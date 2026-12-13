"""Self-contained HTML report for a DevPilot run."""
from __future__ import annotations

import html
import re

from .risk_model import LABELS

e = html.escape
SEV_C = {"critical": "#d33b2f", "high": "#e2761b", "medium": "#c9a000", "low": "#8a93a3"}
VERD_C = {"Request changes": "#d33b2f", "Needs attention": "#e2761b", "Approve with comments": "#00a862", "Approve": "#00a862"}


def _md(md: str) -> str:
    out, ul = [], False
    for line in md.splitlines():
        s = e(line)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        s = re.sub(r"^_(.+)_$", r"<i>\1</i>", s)
        if line.startswith("- ") and not ul:
            out.append("<ul>"); ul = True
        if not line.startswith("- ") and not line.startswith("  ") and ul:
            out.append("</ul>"); ul = False
        if line.startswith("## "):
            out.append(f"<h3>{s[3:]}</h3>")
        elif line.startswith("### "):
            out.append(f"<h4>{s[4:]}</h4>")
        elif line.startswith("- "):
            out.append(f"<li>{s[2:].replace('  ', '<br>', 1) if False else s[2:]}")
        elif line.startswith("  ") and ul:
            out.append(f"<br><span class=mute>{s.strip()}</span></li>")
        elif line.strip():
            out.append(f"<p>{s}</p>")
    if ul:
        out.append("</ul>")
    return "".join(out)


def _tick(t: str) -> str:
    return re.sub(r"`(.+?)`", r"<code>\1</code>", e(t))


def _patch_html(patch: str) -> str:
    rows = []
    for l in patch.splitlines():
        cls = "add" if l.startswith("+") and not l.startswith("+++") else "del" if l.startswith("-") and not l.startswith("---") else "hunk" if l.startswith("@@") else "meta" if l.startswith(("diff", "index", "---", "+++")) else ""
        rows.append(f'<div class="{cls}">{e(l) or "&nbsp;"}</div>')
    return "".join(rows)


def _stat(label, before, after, good):
    return (f'<div class=stat><div class=sl>{label}</div><div class=sv><s>{before}</s><span class=arr>→</span>'
            f'<b style="color:{"#00a862" if good else "#d33b2f"}">{after}</b></div></div>')


def render(*, pr, findings, run, cov, risk, drivers, fixes, findings2, run2, cov2, risk2, drivers2, model,
           verdict, verdict2, gen, funcs, review_md, patch) -> str:
    fixed = {(f.rule, f.file, f.line) for f in fixes if f.accepted}
    ok = [f for f in fixes if f.accepted]

    stats = "".join([
        _stat("Incident risk", f"{risk:.0%}", f"{risk2:.0%}", risk2 < risk),
        _stat("Tests passing", f"{run.passed}/{run.total}", f"{run2.passed}/{run2.total}", not run2.failed),
        _stat("Open findings", len(findings), len(findings2), len(findings2) < len(findings)),
        _stat("Critical vulns", sum(f.severity == "critical" for f in findings), sum(f.severity == "critical" for f in findings2), True),
        _stat("New-line coverage", f"{cov['pct']:.0%}", f"{cov2['pct']:.0%}", cov2["pct"] >= cov["pct"]),
    ])

    steps = [
        ("Ingest", f"{len(pr.files)} files · +{pr.additions}/−{pr.deletions}"),
        ("Analyze", f"{len(findings)} findings"),
        ("Test", f"{run.failed} failing · {cov['pct']:.0%} diff cov"),
        ("Score", f"{risk:.0%} incident risk"),
        ("Auto-fix", f"{len(ok)}/{len(fixes)} verified"),
        ("Gen tests", f"{len(gen.get('catch_original', []))} regression tests"),
        ("Re-check", f"{risk2:.0%} risk · {verdict2}"),
    ]
    pipe = "".join(f'<li><b>{i + 1}. {a}</b><span>{e(b)}</span></li>' for i, (a, b) in enumerate(steps))

    frows = "".join(
        f'<tr><td><span class=sev style="--c:{SEV_C[f.severity]}">{f.severity}</span></td>'
        f'<td><code>{e(f.file)}:{f.line}</code><div class=mute>{f.rule}{" · " + f.cwe if f.cwe else ""}</div></td>'
        f'<td>{_tick(f.message)}</td>'
        f'<td>{"<span class=ok>✓ Auto-fixed</span>" if (f.rule, f.file, f.line) in fixed else "<span class=hum>Needs a human</span>"}</td></tr>'
        for f in findings)

    fcards = "".join(
        f'<div class=fix><div class=fh><b>{e(f.title)}</b><span class=mute>{f.rule} · <code>{e(f.file)}</code> · commit <code>{f.commit}</code></span></div>'
        f'<pre class=code>{"".join(f"<div class=del>- {e(l)}</div>" for l in f.before.splitlines())}'
        f'{"".join(f"<div class=add>+ {e(l)}</div>" for l in f.after.splitlines())}</pre>'
        f'<div class=ft>Tests after this fix: <b>{e(f.tests_after)}</b></div></div>'
        for f in ok)

    trows = "".join(
        f'<li><code>{e(n)}</code><span class=ok>{"✓ fails on original PR, passes after fix" if n in gen.get("catch_original", []) else ""}</span></li>'
        for n in gen.get("generated", []))

    mx = max([d for _, d in drivers] or [1])
    drv = "".join(
        f'<div class=drv><span>{e(LABELS[k])}</span><div class=tr><div style="width:{v / mx * 100:.0f}%"></div></div><b>+{v * 100:.0f}</b></div>'
        for k, v in drivers[:6])

    cplx = "".join(
        f'<div class=drv><span><code>{e(name)}()</code></span><div class=tr><div style="width:{min(d["complexity"], 15) / 15 * 100:.0f}%;background:{"#d33b2f" if d["complexity"] >= 10 else "#00a862"}"></div></div><b>{d["complexity"]}</b></div>'
        for p, fs in funcs.items() if p.startswith("app/") for name, d in fs.items() if d["in_diff"])

    cov_rows = "".join(
        f'<tr><td><code>{e(p)}</code></td><td class=num>{d["covered"]}/{d["lines"]}</td><td class=mute>{", ".join(map(str, d["missed"])) or "—"}</td></tr>'
        for p, d in cov2["files"].items())

    return PAGE.format(
        title=e(pr.title), author=e(pr.author), prior=pr.author_prior_commits, head=e(pr.head), base=e(pr.base),
        v1=verdict, v2=verdict2, c1=VERD_C[verdict], c2=VERD_C[verdict2], stats=stats, pipe=pipe, frows=frows,
        fcards=fcards, trows=trows, drv=drv, cplx=cplx, cov_rows=cov_rows, review=_md(review_md),
        patch=_patch_html(patch), auc=model.auc, n=model.n, nfix=len(ok),
    )


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DevPilot · PR review</title>
<meta name="claude:search" content="A pull-request review report produced by an AI code-review and auto-fix agent on a demo Python repository. It shows the merge verdict and incident risk before and after automatic fixes, security and bug findings with CWE ids, before-and-after code for each verified fix, generated regression tests, risk drivers, complexity and coverage of new code, and the full patch. Similar to a GitHub pull request review or a code-scanning report.">
<meta name="color-scheme" content="light">
<style>
:root{{--ink:#0b0b10;--mute:#666d7a;--line:#e7e9ee;--g:#00a862;--mist:#eafaf2}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;font:15px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Inter,Arial,sans-serif;color:var(--ink);background:#fff}}
code,pre{{font:12.5px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}}
.wrap{{max-width:1240px;margin:0 auto;padding:0 24px}}
.mute{{color:var(--mute);font-size:12.5px}}
@media (prefers-reduced-motion:reduce){{*,*::before,*::after{{animation:none!important;transition:none!important}}}}
</style></head><body>
<style>
.top{{border-bottom:1px solid var(--line)}} .top .wrap{{display:flex;align-items:center;gap:14px;padding-block:14px;flex-wrap:wrap}}
.logo{{font-weight:800;font-size:18px}} .logo i{{font-style:normal;color:var(--g)}}
.br{{margin-left:auto;font-size:13px;color:var(--mute)}} .br code{{background:#f3f4f7;padding:2px 7px;border-radius:6px;color:var(--ink)}}
</style>
<div class=top><div class=wrap><div class=logo>Dev<i>Pilot</i></div><span class=mute>autonomous PR review &amp; auto-fix agent</span>
<div class=br><code>{head}</code> → <code>{base}</code></div></div></div>

<style>
.hero{{background:var(--g);color:#fff}} .hero .wrap{{padding-block:34px 30px;display:grid;grid-template-columns:1.1fr 1fr;gap:28px;align-items:center}}
.hero h1{{font-size:40px;line-height:1.08;margin:0 0 10px;letter-spacing:-.5px}}
.hero p{{margin:0;opacity:.92;font-size:16px}}
.vd{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:16px}}
.vb{{background:#fff;color:var(--c);font-weight:800;padding:6px 14px;border-radius:30px;font-size:14px}}
.vd .arr{{font-size:20px}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}}
.stat{{background:rgba(255,255,255,.96);color:var(--ink);border-radius:12px;padding:12px 14px}}
.sl{{font-size:12px;color:var(--mute)}} .sv{{font-size:24px;font-weight:800;display:flex;align-items:baseline;gap:8px}}
.sv s{{font-size:16px;color:#9aa0ab;font-weight:600}} .stat .arr{{font-size:14px;color:#9aa0ab}}
@media(max-width:820px){{.hero .wrap{{grid-template-columns:1fr}}.hero h1{{font-size:32px}}}}
</style>
<section class=hero><div class=wrap>
<div><h1>DevPilot found {nfix} fixable defects in this PR, fixed them and proved each fix with tests.</h1>
<p>“{title}” by {author} ({prior} earlier commits in this repo).</p>
<div class=vd><span class=vb style="--c:{c1}">{v1}</span><span class=arr>→</span><span class=vb style="--c:{c2}">{v2}</span></div></div>
<div class=stats>{stats}</div>
</div></section>

<style>
.pipe{{list-style:none;margin:0;padding:18px 0;display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;border-bottom:1px solid var(--line)}}
.pipe li{{background:var(--mist);border-radius:10px;padding:10px 12px;font-size:13px}} .pipe b{{display:block}} .pipe span{{color:var(--mute);font-size:12px}}
@media(max-width:900px){{.pipe{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
h2{{font-size:22px;margin:30px 0 4px;letter-spacing:-.2px}} .lead{{color:var(--mute);margin:0 0 12px}}
table{{width:100%;border-collapse:collapse}} td,th{{text-align:left;padding:10px 8px;border-top:1px solid var(--line);vertical-align:top;font-size:14px}}
th{{font-size:12px;color:var(--mute);border-top:0}} .num{{text-align:right}}
.sev{{display:inline-block;font-size:12px;font-weight:700;color:#fff;background:var(--c);padding:2px 9px;border-radius:20px;text-transform:capitalize}}
.ok{{color:var(--g);font-weight:700;font-size:13px}} .hum{{color:#e2761b;font-weight:700;font-size:13px}}
.scroll{{overflow-x:auto}}
</style>
<div class=wrap><ul class=pipe>{pipe}</ul>
<h2>Findings on changed lines</h2><p class=lead>AST analysis of the code this PR adds, with CWE references.</p>
<div class=scroll><table><thead><tr><th>Severity</th><th>Where</th><th>Problem</th><th>Status</th></tr></thead><tbody>{frows}</tbody></table></div>
</div>

<style>
.fixes{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,370px),1fr));gap:14px}}
.fix{{border:1px solid var(--line);border-radius:12px;overflow:hidden}}
.fh{{padding:10px 14px;display:flex;flex-direction:column;gap:2px}}
pre.code{{margin:0;background:#0f1115;color:#d6dae2;padding:10px 0;overflow-x:auto}}
pre.code div{{padding:0 14px;white-space:pre}} .del{{background:rgba(211,59,47,.22);color:#ffb3ab}} .add{{background:rgba(0,168,98,.22);color:#9ff0c8}}
.ft{{padding:8px 14px;font-size:13px;border-top:1px solid var(--line)}}
.tests{{list-style:none;padding:0;margin:0}} .tests li{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:10px 0;border-top:1px solid var(--line)}}
</style>
<div class=wrap>
<h2>Verified auto-fixes</h2><p class=lead>Each fix is its own commit on <code>devpilot/autofix</code>. The full test suite re-runs after every fix; a fix that breaks a test is rolled back.</p>
<div class=fixes>{fcards}</div>
<h2>Generated regression tests</h2><p class=lead>Every security fix ships with a test. Each one was run against the original PR to prove it catches the bug.</p>
<ul class=tests>{trows}</ul>
</div>

<style>
.two{{display:grid;grid-template-columns:1fr 1fr;gap:28px}} @media(max-width:820px){{.two{{grid-template-columns:1fr}}}}
.drv{{display:grid;grid-template-columns:minmax(0,190px) 1fr 42px;gap:10px;align-items:center;font-size:13px;margin:7px 0}}
.drv .tr{{background:#eef0f3;height:10px;border-radius:5px}} .drv .tr div{{height:10px;border-radius:5px;background:#d33b2f}}
.drv b{{text-align:right}}
</style>
<div class=wrap><div class=two>
<div><h2>Why the original PR was risky</h2><p class=lead>Merge-risk model (gradient boosting, {n:,} past PRs, holdout AUC {auc}). Points each factor adds to incident risk.</p>{drv}</div>
<div><h2>Complexity of new functions</h2><p class=lead>Cyclomatic complexity; 10 or more is flagged for refactoring.</p>{cplx}
<h2 style="font-size:17px">Coverage of new lines after fixes</h2>
<table><thead><tr><th>File</th><th class=num>Covered</th><th>Uncovered lines</th></tr></thead><tbody>{cov_rows}</tbody></table></div>
</div></div>

<style>
.rev{{border:1px solid var(--line);border-radius:12px;padding:6px 20px 14px;margin-top:10px}}
.rev h3{{font-size:17px}} .rev h4{{margin:16px 0 4px}} .rev ul{{padding-left:20px;margin:4px 0}} .rev li{{margin:5px 0}}
.rev code{{background:#f3f4f7;padding:1px 5px;border-radius:4px}}
details{{margin:26px 0 10px}} summary{{cursor:pointer;font-weight:700;font-size:18px}}
.patch{{background:#0f1115;color:#d6dae2;border-radius:12px;padding:12px 0;overflow-x:auto;margin-top:10px}}
.patch div{{padding:0 14px;white-space:pre;font:12.5px/1.55 ui-monospace,Menlo,Consolas,monospace}}
.patch .hunk{{color:#8ab4ff}} .patch .meta{{color:#8a93a3}}
footer{{color:var(--mute);font-size:12.5px;padding:20px 0 40px}}
</style>
<div class=wrap>
<h2>Review posted to the PR</h2><div class=rev>{review}</div>
<details><summary>Full auto-fix patch</summary><div class=patch>{patch}</div></details>
<footer>Demo run on a generated sample repository (“shopkart”). The merge-risk model is trained on synthetic PR history; train it on your own merged PRs for real use.</footer>
</div>
</body></html>"""
