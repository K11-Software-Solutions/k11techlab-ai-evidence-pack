"""Normalize native eval exports without carrying prompts, answers, or logs forward."""

import xml.etree.ElementTree as ET
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE
from collections import Counter

from .report import EvidenceError, array_value, boolean, build_pack, need, new_pack, object_value, parse_json, read_input


FORMATS = ("auto", "rag-eval", "deepeval", "promptfoo", "pytest")
EXTERNAL = {
    "deepeval": ("DeepEval", "deepeval_test_run", "Saved test run"),
    "promptfoo": ("Promptfoo", "promptfoo_eval", "Exported eval rows"),
    "pytest": ("pytest", "pytest_junit", "JUnit XML suite"),
}
DEEPEVAL_CASES = ("testCases", "conversationalTestCases")
ISSUE_LABELS = {
    "metric_error": "Metric evaluation error", "case_failed": "Case did not pass",
    "case_not_evaluated": "No case-level judgment recorded", "provider_error": "Evaluation execution error",
    "assertion_failed": "Assertion did not pass", "junit_error": "Test execution error",
    "junit_failure": "Test assertion failed", "junit_skipped": "Test skipped or expected failure",
}
VERDICT_PRECEDENCE = ("error", "fail", "pass")


def checked_number(value, *, nonnegative=False):
    if value is None:
        return None
    need(type(value) in (int, float) and abs(value) <= 1e308 and (not nonnegative or value >= 0),
         "imported score, threshold, or duration is not a valid number")
    return value


def safe_label(value, fallback):
    if not isinstance(value, str) or not value.isprintable() or not value.strip():
        return fallback
    return value.strip()[:200]


def make_case(index, label, include, status, issues, checks=(), **fields):
    alias = f"case-{index:03}"
    return {"id": safe_label(label, alias) if include else alias, "status": status, "issues": issues,
            "checks": list(checks), **{key: value for key, value in fields.items() if value is not None}}


def make_check(index, label, include, status, *, score=None, threshold=None):
    alias = f"check-{index:02}"
    check = {"id": safe_label(label, alias) if include else alias, "status": status}
    for key, value in (("score", score), ("threshold", threshold)):
        if value is not None:
            check[key] = checked_number(value)
    return check


def deep_payload(source):
    nested = source.get("testRunData")
    return nested if isinstance(nested, dict) else source


def deepeval_cases(source, include):
    payload = deep_payload(source)
    need(any(key in payload for key in DEEPEVAL_CASES), "expected a saved DeepEval test run with test cases")
    for key in DEEPEVAL_CASES:
        array_value(payload.get(key, []))
    rows = (row for key in DEEPEVAL_CASES for row in payload.get(key, []))
    for index, item in enumerate(rows, 1):
        row = object_value(item)
        success = row.get("success")
        need(success is None or type(success) is bool, "invalid DeepEval case success flag")
        checks = []
        metric_errors = False
        raw_checks = row.get("metricsData")
        for n, data in enumerate(array_value(raw_checks) if raw_checks is not None else [], 1):
            metric = object_value(data)
            valid = metric.get("success")
            need(valid is None or type(valid) is bool, "invalid DeepEval metric success flag")
            flaky = metric.get("flaky", False)
            boolean(flaky)
            if metric.get("error"):
                status = "error"
                metric_errors |= not flaky
            else:
                status = "skip" if valid is None else "pass" if valid else "fail"
            checks.append(make_check(n, metric.get("name"), include, status,
                                     score=metric.get("score"), threshold=metric.get("threshold")))
        if metric_errors:
            status, issues = "error", ["metric_error"]
        elif success is None:
            status, issues = "skip", ["case_not_evaluated"]
        elif success:
            status, issues = "pass", []
        else:
            status, issues = "fail", ["case_failed"]
        yield make_case(index, row.get("name"), include, status, issues, checks,
                        duration_seconds=checked_number(row.get("runDuration"), nonnegative=True))


def promptfoo_version(source):
    results = object_value(source.get("results"))
    versions = [item["version"] for item in (source, results) if "version" in item]
    need(versions and all(type(version) is int and version == 3 for version in versions),
         "unsupported Promptfoo export version; expected 3")
    return 3


def promptfoo_cases(source, include):
    for index, item in enumerate(array_value(source["results"].get("results")), 1):
        row = object_value(item)
        success = boolean(row.get("success"))
        reason = row.get("failureReason", 0)
        need(type(reason) is int and reason in (0, 1, 2), "unknown Promptfoo failure reason code")
        grading = object_value(row["gradingResult"]) if row.get("gradingResult") is not None else {}
        provider = row.get("response")
        execution_error = reason == 2 or (isinstance(provider, dict) and bool(provider.get("error")))
        if not success and not grading and reason != 1 and row.get("error"):
            execution_error = True
        need(not (success and (execution_error or reason == 1)), "Promptfoo result status disagrees with failure reason")
        checks = []
        for n, result in enumerate(array_value(grading.get("componentResults", [])), 1):
            component = object_value(result)
            assertion = component.get("assertion")
            name = assertion.get("type") if isinstance(assertion, dict) else None
            status = "pass" if boolean(component.get("pass")) else "fail"
            checks.append(make_check(n, name, include, status, score=component.get("score")))
        status = "error" if execution_error else "pass" if success else "fail"
        issues = ["provider_error"] if status == "error" else ["assertion_failed"] if status == "fail" else []
        latency = checked_number(row.get("latencyMs"), nonnegative=True)
        test = row.get("testCase")
        name = row.get("description") or (test.get("description") if isinstance(test, dict) else None)
        yield make_case(index, name, include, status, issues, checks,
                        score=checked_number(row.get("score")),
                        duration_seconds=latency / 1000 if latency is not None else None)


class NoDoctype(ET.TreeBuilder):
    def doctype(self, name, public_id, system_id):
        raise EvidenceError("DTD declarations are not allowed in JUnit XML")


def junit_root(raw):
    try:
        root = ET.fromstring(raw, parser=ET.XMLParser(target=NoDoctype()))
    except (ET.ParseError, LookupError, ValueError) as error:
        if isinstance(error, EvidenceError):
            raise
        raise EvidenceError("evaluation report is not valid JUnit XML") from None
    need(xml_tag(root) in ("testsuite", "testsuites"), "expected a JUnit testsuite or testsuites root")
    return root


def xml_tag(node):
    return node.tag.rsplit("}", 1)[-1]


def junit_rows(root):
    stack = [root]
    while stack:
        node = stack.pop()
        tag = xml_tag(node)
        if tag == "testcase":
            yield node
        elif tag in ("testsuite", "testsuites"):
            stack.extend(reversed(node))


def junit_cases(root, include):
    junit_codes = {"error": ("error", "junit_error"), "failure": ("fail", "junit_failure"),
                   "skipped": ("skip", "junit_skipped")}
    for index, row in enumerate(junit_rows(root), 1):
        findings = {xml_tag(child) for child in row}
        need(row.get("name"), "JUnit testcase is missing its name")
        kinds = [junit_codes[tag] for tag in junit_codes if tag in findings]
        status = kinds[0][0] if kinds else "pass"
        duration = row.get("time")
        if duration is not None:
            try:
                duration = checked_number(float(duration), nonnegative=True)
            except EvidenceError:
                raise
            except ValueError:
                raise EvidenceError("invalid testcase duration in JUnit XML") from None
        name = ".".join(filter(None, (row.get("classname"), row.get("name"))))
        yield make_case(index, name, include, status, [code for _, code in kinds], duration_seconds=duration)


def detect_json(source):
    matches = []
    if {"schema_version", "mode", "manifest"} <= source.keys():
        matches.append("rag-eval")
    if any(key in deep_payload(source) for key in DEEPEVAL_CASES):
        matches.append("deepeval")
    if isinstance(source.get("results"), dict) and "results" in source["results"]:
        matches.append("promptfoo")
    need(len(matches) == 1, "cannot identify the JSON format; use --input-format for a supported export")
    return matches[0]


def looks_like_xml(raw):
    if raw.startswith((BOM_UTF16_BE, BOM_UTF16_LE)):
        return raw[:128].decode("utf-16", errors="ignore").lstrip().startswith("<")
    return raw.removeprefix(BOM_UTF8).lstrip().startswith((b"<", b"\0<"))


def import_pack(path, *, input_format="auto", include_identifiers=False, source_commit=None):
    need(input_format in FORMATS, "unsupported report input format")
    raw, digest = read_input(path)
    if input_format == "auto" and looks_like_xml(raw):
        input_format = "pytest"
    if input_format == "pytest":
        rows, version = junit_cases(junit_root(raw), include_identifiers), None
    else:
        source = object_value(parse_json(raw))
        fmt = detect_json(source) if input_format == "auto" else input_format
        if fmt == "rag-eval":
            return build_pack(source, digest, include_identifiers=include_identifiers, source_commit=source_commit)
        if fmt == "deepeval":
            rows, version = deepeval_cases(source, include_identifiers), None
        else:
            rows, version = promptfoo_cases(source, include_identifiers), promptfoo_version(source)
        input_format = fmt
    cases = list(rows)
    totals = Counter(case["status"] for case in cases)
    reported = next((status for status in VERDICT_PRECEDENCE if totals[status]), None)
    name, mode, _ = EXTERNAL[input_format]
    pack = new_pack(name, version, digest, mode, "imported_run", {}, reported or "error",
                    include_identifiers=include_identifiers, source_commit=source_commit)
    pack["metrics"] = {"case_count": len(cases), "cases_passed": totals["pass"], "cases_failed": totals["fail"],
                       "cases_errored": totals["error"], "cases_skipped": totals["skip"]}
    pack["cases"] = cases
    if reported is None:
        pack["note"] = "No completed test outcome was recorded. An empty or all-skipped run is not a pass."
    return pack
