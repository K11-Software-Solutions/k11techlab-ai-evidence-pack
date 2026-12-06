"""Render standalone HTML with no external assets, scripts, or network requests."""

from html import escape

from .importers import EXTERNAL, ISSUE_LABELS
from .report import METRICS, MODES, RAG_RATES, SCOPES


STYLES = """
:root{color-scheme:light;--ink:#17292c;--muted:#475a60;--line:#cddbd9;--surface:#f4f8f7;--teal:#0b6259}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main{width:min(100% - 2rem,68rem);margin:0 auto;padding-bottom:2.5rem}
header{border-bottom:2px solid var(--teal);padding:1.75rem 0 1.15rem}
h1,h2,h3,p,dl{margin:0}h1{font-size:2rem;line-height:1.15;margin:.25rem 0 .5rem}
h2{font-size:1.25rem;margin-bottom:.75rem}h3{font-size:1.05rem}
.brand{font-size:.8rem;font-weight:750;text-transform:uppercase;color:var(--teal)}
.sub,.note,dt,footer{color:var(--muted)}.note{font-size:.9rem}
section{padding:1.4rem 0;border-bottom:1px solid var(--line)}
a{color:var(--teal);text-underline-offset:.19em}a:focus-visible,summary:focus-visible{outline:2px solid var(--teal);outline-offset:3px}
.result{display:inline-block;font-size:.8rem;font-weight:750;text-transform:uppercase;padding:.15rem .55rem;border-radius:4px}
.pass{color:#12552f;background:#d9f3e2}.fail{color:#852633;background:#fae4e8}.error{color:#734509;background:#fbeccf}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,11rem),1fr));gap:.7rem;margin:0}
.metrics div{border:1px solid var(--line);border-radius:6px;padding:.65rem .8rem;min-width:0}
.metrics dt,.source dt{font-size:.82rem}.metrics dd{font-size:1.18rem;font-weight:700;margin:0}
.source{display:grid;grid-template-columns:minmax(8rem,1fr) 3fr;gap:.4rem .8rem}.source dd{margin:0;min-width:0}
code{font-size:.84em;overflow-wrap:anywhere}summary{cursor:pointer;padding:.75rem 0;overflow-wrap:anywhere}
details+details{border-top:1px solid var(--line)}.case-body{padding:0 0 .75rem 1rem}.case-body ul{margin:.4rem 0;padding-left:1.25rem}
.compare{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
.transcript{padding:1rem;border:1px solid var(--line);border-radius:8px;min-width:0}
.transcript h3{margin-bottom:.65rem}.messages{display:grid;gap:.65rem;margin-bottom:.8rem}
.message{padding:.6rem .8rem;background:var(--surface);border-left:3px solid #7ba9a3;overflow-wrap:anywhere}
.message strong{display:block;font-size:.8rem;color:var(--teal)}
blockquote{margin:.5rem 0 0;padding:.7rem .9rem;border-left:3px solid var(--teal);background:var(--surface)}
footer{padding-top:1rem;font-size:.85rem}
@media(max-width:40rem){.compare,.source{grid-template-columns:1fr}.source dd{margin-bottom:.3rem}h1{font-size:1.65rem}}
@media print{body{font-size:12pt}main{width:100%}summary{cursor:auto}}
"""


def page(title, subtitle, content, *, footer, extra_styles=""):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{escape(title)} | K11 AI Evidence Pack</title>
<style>{STYLES}{extra_styles}</style>
</head>
<body><main>
<header><p class="brand">K11 AI Evidence Pack</p><h1>{escape(title)}</h1><p class="sub">{escape(subtitle)}</p></header>
{content}
<footer>{escape(footer)}</footer>
</main></body></html>
"""


def badge(verdict):
    return f'<span class="result {escape(verdict)}">{escape(verdict)}</span>'


def value_string(key, value):
    if value is None:
        return "Not applicable"
    if key in (*RAG_RATES, "agreement"):
        return f"{value:.1%}"
    return str(value)


def imported_case_html(case):
    issues = "; ".join(ISSUE_LABELS[code] for code in case["issues"]) or "None recorded"
    summary = []
    if "score" in case:
        summary.append(f'<p>Score: {case["score"]}</p>')
    if "duration_seconds" in case:
        summary.append(f'<p>Duration: {case["duration_seconds"]:.3f} s</p>')
    summary.append(f"<p>Findings: {issues}.</p>")
    if case["checks"]:
        rows = []
        for check in case["checks"]:
            scores = "".join(f' &middot; {key.title()} {check[key]}' for key in ("score", "threshold") if key in check)
            rows.append(f'<li>{escape(check["id"])} {badge(check["status"])}{scores}</li>')
        summary.append("<ul>" + "".join(rows) + "</ul>")
    return "".join(summary)


def case_html(case):
    if "expected" in case:
        body = f'<p>Expected: {case["expected"]}; observed: {case["observed"]}.</p>'
    elif "checks" in case:
        body = imported_case_html(case)
    else:
        issues = ", ".join(case["issues"]) or "None recorded"
        body = (f'<p>Expected: {case["expected_outcome"]}; observed: {case["actual_outcome"]}. '
                f'Task complete: {"yes" if case["task_complete"] else "no"}.</p>'
                f'<p>Retrieved chunks: {case["retrieved_count"]}; missing: {case["missing_evidence_count"]}.</p>'
                f'<p>Issues: <code>{escape(issues)}</code>.</p>')
        if case["claims"]:
            rows = []
            for claim in case["claims"]:
                citation = f' (<code>{escape(claim["citation"])}</code>)' if "citation" in claim else ""
                context = "in context" if claim["citation_in_context"] else "not in context"
                rows.append(f'<li>Claim {claim["index"]}: {claim["verdict"]}; citation {context}{citation}</li>')
            body += "<ul>" + "".join(rows) + "</ul>"
    for role, models in case.get("models", {}).items():
        names = ", ".join(f"{key.replace('_', ' ')}: {escape(value)}" for key, value in models.items())
        body += f"<p>{role.title()} model: {names}.</p>"
    expanded = " open" if case["status"] in ("fail", "error") else ""
    return (f'<details{expanded}><summary><strong>{escape(case["id"])}</strong> {badge(case["status"])}</summary>'
            f'<div class="case-body">{body}</div></details>')


def report_html(pack):
    source = pack["source"]
    imported = source["mode"] not in MODES
    if pack["metrics"]:
        labels = METRICS | {"case_count": "Cases recorded"} if imported else METRICS
        metrics = "".join(f'<div><dt>{labels[key]}</dt><dd>{value_string(key, value)}</dd></div>'
                          for key, value in pack["metrics"].items())
        results = f'<dl class="metrics">{metrics}</dl>'
        if "note" in pack:
            results = f'<p class="note">{escape(pack["note"])}</p>' + results
        cases = '<section aria-labelledby="cases"><h2 id="cases">Case results</h2>'
        if not pack["identifiers_included"]:
            cases += '<p class="note">Case numbers are local to this report. Source identifiers are omitted.</p>'
        cases += "".join(case_html(case) for case in pack["cases"]) + "</section>"
    else:
        results = f'<p>{escape(pack["note"])}</p>'
        cases = ""
    fingerprints = {
        "Input report SHA-256": source["report_sha256"],
        **{key.replace("_", " "): value for key, value in source["fingerprints"].items()},
    }
    if "declared_commit" in source:
        fingerprints["Declared source commit"] = source["declared_commit"]
    hashes = "".join(f'<dt>{name}</dt><dd><code>{escape(value)}</code></dd>' for name, value in fingerprints.items())
    if imported:
        name = source["evaluator"]
        _, _, scope = EXTERNAL[name.lower()]
        title, subtitle = f"{name} evaluation evidence", f"Imported results / {scope}"
    else:
        scope = SCOPES[source["scope"]]
        title, subtitle = "RAG evaluation evidence", f'{MODES[source["mode"]]} / {scope}'
    content = (f'<section aria-labelledby="result"><h2 id="result">Evaluation result {badge(pack["verdict"])}</h2>'
               f'{results}</section>{cases}<section aria-labelledby="source"><h2 id="source">Provenance</h2>'
               f'<dl class="source"><dt>Evaluation scope</dt><dd>{scope}</dd>{hashes}</dl>'
               '<p><a href="report.json">View JSON report</a></p></section>')
    return page(title, subtitle, content, extra_styles="\n.skip{color:#394b52;background:#edf1f1}\n" if imported else "",
                footer="Imported evaluation evidence, not a certification or release approval. Raw answers and judge reasons are omitted.")
