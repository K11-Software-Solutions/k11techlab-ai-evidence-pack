"""Shared evidence envelope and the K11 RAG Eval schema-v1 adapter."""

import hashlib
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile


MODES = {
    "replay_baseline": "Offline replay",
    "replay_regressed": "Offline regression replay",
    "live_rag": "Live RAG evaluation",
    "live_judge_calibration": "Live judge calibration",
}
SCOPES = {
    "golden_suite": "Golden suite",
    "single_case_smoke": "Single-case smoke check",
    "judge_calibration": "Judge calibration only",
    "unknown": "Scope not recorded",
}
METRICS = {
    "case_count": "Cases evaluated", "cases_passed": "Cases passed",
    "cases_failed": "Cases failed", "cases_errored": "Cases with errors", "cases_skipped": "Cases skipped",
    "retrieval_recall_at_3": "Retrieval recall@3", "faithfulness": "Faithfulness",
    "hallucination_flag_rate": "Flagged claim rate", "task_completion": "Task completion",
    "claim_units": "Claim units", "supported": "Supported claims", "unsupported": "Unsupported claims",
    "contradicted": "Contradicted claims", "count": "Calibration cases", "matched": "Matched labels",
    "agreement": "Judge agreement", "false_support": "False support",
}
RAG_RATES = ("retrieval_recall_at_3", "faithfulness", "hallucination_flag_rate", "task_completion")
RAG_COUNTS = ("case_count", "cases_passed", "claim_units", "supported", "unsupported", "contradicted")
CALIBRATION_COUNTS = ("count", "matched", "false_support")
VERDICTS = ("supported", "unsupported", "contradicted")
OUTCOMES = ("answer", "abstain")
ISSUE = re.compile(r"(?:required_evidence_missing|wrong_outcome|incomplete_answer|"
                   r"(?:citation_not_retrieved|unsupported_claim|contradicted_claim):[1-8])\Z")
HASH = re.compile(r"[0-9a-f]{64}\Z")
MAX_BYTES = 10 * 1024 * 1024


class EvidenceError(ValueError):
    """Invalid, unsupported, or unreadable evaluator output."""


def need(condition, message):
    if not condition:
        raise EvidenceError(message)


def object_value(value):
    need(isinstance(value, dict), "expected a JSON object")
    return value


def array_value(value):
    need(isinstance(value, list), "expected a JSON array")
    return value


def boolean(value):
    need(type(value) is bool, "expected a boolean result")
    return value


def count(value):
    need(type(value) is int and 0 <= value <= 10**9, "expected a nonnegative integer count")
    return value


def rate(value):
    need(value is None or (type(value) in (int, float) and 0 <= value <= 1), "expected a fraction or null")
    return value


def label(value):
    need(isinstance(value, str) and 0 < len(value) <= 200 and value.strip() and value.isprintable(),
         "expected a nonempty identifier of at most 200 printable characters")
    return value


def choice(value, choices, message):
    need(isinstance(value, str) and value in choices, message)
    return value


def read_input(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        need(len(raw) <= MAX_BYTES, "evaluation report exceeds 10 MiB")
        return raw, hashlib.sha256(raw).hexdigest()
    except OSError:
        raise EvidenceError("could not read the evaluation report") from None


def parse_json(raw):
    def unique(pairs):
        output = dict(pairs)
        need(len(output) == len(pairs), "duplicate JSON keys in evaluation report")
        return output

    def reject_constant(_):
        raise EvidenceError("non-finite JSON number in evaluation report")

    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise EvidenceError("evaluation report is not valid JSON") from None


def read_report(path):
    raw, digest = read_input(path)
    return parse_json(raw), digest


def new_pack(evaluator, source_version, digest, mode, scope, fingerprints, verdict,
             *, include_identifiers, source_commit):
    pack = {
        "schema_version": 1,
        "source": {"evaluator": evaluator, "schema_version": source_version, "report_sha256": digest,
                   "mode": mode, "scope": scope, "fingerprints": fingerprints},
        "verdict": verdict,
        "identifiers_included": include_identifiers,
        "metrics": {}, "cases": [],
    }
    if source_commit is not None:
        need(re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", source_commit), "source commit must be a full Git hash")
        pack["source"]["declared_commit"] = source_commit.lower()
    return pack


def safe_models(trace):
    models = {}
    for role in ("generator", "judge"):
        data = trace if role == "judge" and "requested_model" in trace else trace.get(role)
        if isinstance(data, dict):
            clean = {k: label(data[k]) for k in ("requested_model", "reported_model") if data.get(k) is not None}
            if clean:
                models[role] = clean
    return models


def rag_case(row, case_id, include_identifiers):
    issues = array_value(row.get("issues"))
    passed = boolean(row.get("passed"))
    need(passed == (not issues), "case status disagrees with its issue list")
    claims = []
    for n, item in enumerate(array_value(row.get("units")), 1):
        unit = object_value(item)
        need(count(unit.get("index")) == n, "invalid claim index")
        claim = {"index": n, "verdict": choice(unit.get("verdict"), VERDICTS, "unknown claim verdict"),
                 "citation_in_context": boolean(unit.get("citation_in_context"))}
        if include_identifiers:
            claim["citation"] = label(unit.get("citation"))
        claims.append(claim)
    case = {
        "id": case_id, "status": "pass" if passed else "fail",
        "expected_outcome": choice(row.get("expected_outcome"), OUTCOMES, "unknown expected outcome"),
        "actual_outcome": choice(row.get("actual_outcome"), OUTCOMES, "unknown actual outcome"),
        "task_complete": boolean(row.get("task_complete")),
        "retrieved_count": len(array_value(row.get("retrieved_ids"))),
        "missing_evidence_count": len(array_value(row.get("required_evidence_missing"))),
        "issues": [item if isinstance(item, str) and ISSUE.fullmatch(item) else "unrecognized_issue" for item in issues],
        "claims": claims,
    }
    if include_identifiers:
        case.update(slice=label(row.get("slice")),
                    retrieved_ids=[label(x) for x in row["retrieved_ids"]],
                    missing_evidence_ids=[label(x) for x in row["required_evidence_missing"]])
    return case


def build_pack(source, digest, *, include_identifiers=False, source_commit=None):
    source = object_value(source)
    need(type(source.get("schema_version")) is int and source["schema_version"] == 1,
         "unsupported K11 RAG Eval schema version; expected 1")
    mode = choice(source.get("mode"), MODES, "unsupported evaluation mode")
    calibration = mode == "live_judge_calibration"
    manifest = object_value(source.get("manifest"))
    source_metrics = object_value(source.get("metrics"))
    rows = array_value(source.get("cases"))
    passed = boolean(source_metrics.get("passed"))
    error = "error_type" in source
    scope = manifest.get("scope", "unknown")
    if calibration and not error:
        scope = "judge_calibration"
    scope = choice(scope, SCOPES, "unsupported evaluation scope")
    fingerprints = {}
    for key in ("case_data_sha256", "corpus_sha256", "replay_sha256"):
        if key in manifest:
            value = manifest[key]
            need(isinstance(value, str) and HASH.fullmatch(value), "invalid dataset fingerprint")
            fingerprints[key] = value
    verdict = "error" if error else "pass" if passed else "fail"
    pack = new_pack("K11 RAG Eval", 1, digest, mode, scope, fingerprints, verdict,
                    include_identifiers=include_identifiers, source_commit=source_commit)
    if error:
        need(not passed and not rows, "inconsistent upstream error report")
        pack["note"] = "The evaluator recorded an execution error. No test outcome is available."
        return pack
    need(bool(rows), "a completed evaluation must contain cases")
    if scope == "single_case_smoke":
        need(len(rows) == 1, "smoke check must contain exactly one case")
    metrics = {k: count(source_metrics.get(k)) for k in (CALIBRATION_COUNTS if calibration else RAG_COUNTS)}
    for key in (("agreement",) if calibration else RAG_RATES):
        need(key in source_metrics, "missing expected evaluation rate")
        metrics[key] = rate(source_metrics[key])
    pack["metrics"] = metrics
    seen = set()
    for index, item in enumerate(rows, 1):
        row = object_value(item)
        original = label(row.get("id"))
        need(original not in seen, "duplicate upstream case IDs")
        seen.add(original)
        case_id = original if include_identifiers else f"case-{index:03}"
        if calibration:
            expected = choice(row.get("expected"), VERDICTS, "unknown expected judgment")
            observed = choice(row.get("observed"), VERDICTS, "unknown observed judgment")
            case = {"id": case_id, "status": "pass" if expected == observed else "fail",
                    "expected": expected, "observed": observed}
        else:
            case = rag_case(row, case_id, include_identifiers)
        if include_identifiers and isinstance(row.get("trace"), dict):
            if models := safe_models(row["trace"]):
                case["models"] = models
        pack["cases"].append(case)
    matches = sum(case["status"] == "pass" for case in pack["cases"])
    totals = (metrics["count"], metrics["matched"]) if calibration else (metrics["case_count"], metrics["cases_passed"])
    need(totals == (len(rows), matches), "case counts disagree with the upstream summary")
    if not calibration:
        need(passed == (matches == len(rows)), "verdict disagrees with the upstream case results")
    return pack


def write_text(path, text):
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", newline="\n", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text)
        temporary.replace(path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def convert(input_file, output_dir, *, include_identifiers=False, source_commit=None, input_format="auto"):
    from .html import report_html
    from .importers import import_pack

    pack = import_pack(input_file, input_format=input_format, include_identifiers=include_identifiers,
                       source_commit=source_commit)
    json_file, html_file = output_dir / "report.json", output_dir / "report.html"
    need(input_file.resolve() not in (json_file.resolve(), html_file.resolve()), "output would overwrite the input report")
    output_dir.mkdir(parents=True, exist_ok=True)
    write_text(json_file, json.dumps(pack, indent=2, allow_nan=False) + "\n")
    write_text(html_file, report_html(pack))
    return pack
