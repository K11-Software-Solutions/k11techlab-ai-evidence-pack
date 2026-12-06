"""Generate an offline gallery from synthetic exports for all four importers."""

import subprocess
import sys
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from .html import badge, page
from .report import EvidenceError, convert, need, read_report, write_text


QUESTION = "How many calendar days do I have to request a refund for an unused standard ferry ticket?"
POLICY = "Request a refund for an unused standard ticket within 14 calendar days of purchase. There is no refund service fee."
DEMO_DATA = Path(__file__).with_name("demo_data")
SAMPLES = (
    ("deepeval", "deepeval.json", "Saved test-run JSON", "Inspect a metric score against its threshold."),
    ("promptfoo", "promptfoo.json", "Evaluation JSON v3", "Inspect the assertion that rejected a chatbot answer."),
    ("pytest", "pytest.xml", "JUnit XML", "Compare a failed assertion, a setup error, and a skipped test."),
)
GALLERY_STYLES = """
.importer-list{padding:0;margin:0;list-style:none}
.importer-list li{display:grid;grid-template-columns:minmax(10rem,1fr) minmax(11rem,1.45fr) minmax(10rem,.8fr);align-items:center;gap:.65rem 1rem;padding:.8rem 0}
.importer-list li+li{border-top:1px solid var(--line)}
.importer-list h3{margin-bottom:.12rem}.sample-links{display:flex;flex-wrap:wrap;gap:.2rem .8rem}
.sample-links a{font-weight:650}.sample-evidence{font-size:.9rem}
.replay-title{font-size:1.25rem;margin-bottom:.7rem}
#rag-replay ~ .compare{margin-top:1rem}
@media(max-width:45rem){.importer-list li{grid-template-columns:1fr}.sample-links{justify-content:flex-start}}
"""


def replay_runner(rag_eval_dir, output_dir):
    runner = rag_eval_dir.resolve() / "run_rag_eval.py"
    need(runner.is_file(), "K11 RAG Eval checkout does not contain run_rag_eval.py")
    for variant, expected in (("before", 1), ("after", 0)):
        args = [sys.executable, "-B", str(runner), "--case", "refund-window", "--include-text",
                "--report", str(output_dir / f"{variant}.json")]
        if variant == "before":
            args.append("--regressed")
        try:
            result = subprocess.run(args, capture_output=True, check=False, timeout=30)
        except subprocess.TimeoutExpired:
            raise EvidenceError("offline replay timed out") from None
        need(result.returncode == expected, f"{variant} replay returned an unexpected exit code")


def display_variant(name, raw_path, output_dir):
    pack = convert(raw_path, output_dir / name, include_identifiers=True)
    raw, _ = read_report(raw_path)
    before = name == "before"
    day_count = "30 calendar days" if before else "14 calendar days"
    need(pack["verdict"] == ("fail" if before else "pass") and len(pack["cases"]) == 1
         and pack["cases"][0]["id"] == "refund-window", "demo replay did not match the expected refund case result")
    claims = raw["cases"][0]["units"]
    reply = " ".join(unit.get("text", "") for unit in claims)
    need(day_count in reply and pack["source"]["scope"] == "single_case_smoke",
         "demo replay was not the synthetic refund-window example")
    title = "Before: wrong refund window" if before else "After: grounded answer"
    finding = "The cited policy contradicts the 30-day claim." if before else "The 14-day answer matches the cited policy."
    return f"""<article class="transcript">
<h3>{title} {badge(pack['verdict'])}</h3>
<div class="messages">
<p class="message"><strong>Customer</strong>{escape(QUESTION)}</p>
<p class="message"><strong>Chatbot replay</strong>{escape(reply)}</p>
</div>
<p>{finding}</p>
<p><a href="{name}/report.html">View {name} HTML</a> &middot; <a href="{name}/report.json">View JSON</a></p>
</article>"""


def importer_gallery(output_dir):
    rows = ["""<li><div><h3>K11 RAG Eval</h3><p class="note">Schema v1 JSON</p></div>
<div class="sample-evidence"><p>Compare a contradicted answer with the grounded correction.</p>
<p class="note">1 smoke case in each replay</p></div>
<div class="sample-links"><a href="#rag-replay">View before and after</a></div></li>"""]
    for name, source_file, source_label, summary in SAMPLES:
        pack = convert(DEMO_DATA / source_file, output_dir / name, input_format=name, include_identifiers=True)
        evaluator = pack["source"]["evaluator"]
        status = ", ".join(f"{pack['metrics'][key]} {label}" for key, label in (
            ("cases_passed", "passed"), ("cases_failed", "failed"),
            ("cases_errored", "with errors"), ("cases_skipped", "skipped"),
        ) if pack["metrics"][key])
        rows.append(f"""<li><div><h3>{escape(evaluator)} {badge(pack['verdict'])}</h3><p class="note">{escape(source_label)}</p></div>
<div class="sample-evidence"><p>{escape(summary)}</p><p class="note">{escape(status)}</p></div>
<div class="sample-links"><a href="{name}/report.html" aria-label="{escape(evaluator)} HTML report">HTML</a>
<a href="{name}/report.json" aria-label="{escape(evaluator)} JSON report">JSON</a></div></li>""")
    return '<section aria-labelledby="importers"><h2 id="importers">Sample reports</h2><ul class="importer-list">' + "".join(rows) + "</ul></section>"


def demo(output_dir, *, rag_eval_dir=None):
    with TemporaryDirectory(prefix="k11-evidence-demo-") as folder:
        raw_dir = Path(folder).resolve() if rag_eval_dir else DEMO_DATA
        if rag_eval_dir:
            replay_runner(rag_eval_dir, raw_dir)
        variants = "".join(display_variant(name, raw_dir / f"{name}.json", output_dir) for name in ("before", "after"))
    gallery = importer_gallery(output_dir)
    body = f"""{gallery}
<section aria-labelledby="rag-replay"><h2 id="rag-replay" class="replay-title">K11 RAG Eval: before and after</h2>
<h3 id="policy">Source: <code>refund-policy#1</code></h3>
<blockquote>{escape(POLICY)}</blockquote>
<div class="compare">{variants}</div></section>"""
    write_text(output_dir / "index.html", page("Four importers, one evidence format",
               "Refund chatbot / Synthetic offline examples", body, extra_styles=GALLERY_STYLES,
               footer="Synthetic examples only. No live model, API key, or network call. These reports do not measure production performance."))
