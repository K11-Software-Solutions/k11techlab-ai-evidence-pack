import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from k11_evidence_pack.demo import DEMO_DATA
from k11_evidence_pack.report import EvidenceError, build_pack, convert, read_report


ROOT = Path(__file__).resolve().parents[1]
BEFORE = DEMO_DATA / "before.json"
AFTER = DEMO_DATA / "after.json"


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)

    def invoke(self, *args):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
        return subprocess.run([sys.executable, "-m", "k11_evidence_pack", *map(str, args)],
                              cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)

    def read(self, variant, kind="json"):
        return (self.output / variant / f"report.{kind}").read_text(encoding="utf-8")

    def test_real_before_and_after_inputs(self):
        before = convert(BEFORE, self.output / "before")
        after = convert(AFTER, self.output / "after")
        self.assertEqual((before["verdict"], after["verdict"]), ("fail", "pass"))
        self.assertEqual(before["metrics"]["hallucination_flag_rate"], 0.5)
        self.assertEqual(after["metrics"]["faithfulness"], 1)
        self.assertIn("contradicted_claim:1", before["cases"][0]["issues"])
        self.assertEqual(before["cases"][0]["id"], "case-001")
        self.assertNotEqual(before["source"]["report_sha256"], after["source"]["report_sha256"])
        self.assertEqual(before["source"]["fingerprints"], after["source"]["fingerprints"])
        self.assertIn("Single-case smoke check", self.read("before", "html"))
        self.assertEqual(json.loads(self.read("after")), after)

    def test_allowlist_drops_sensitive_unknown_fields_and_escapes_identifiers(self):
        raw, _ = read_report(BEFORE)
        raw["manifest"]["secret"] = "PRIVATE_SENTINEL"
        raw["cases"][0]["reason"] = "PRIVATE_SENTINEL"
        raw["cases"][0]["units"][0]["reason"] = "PRIVATE_SENTINEL"
        raw["cases"][0]["units"][0]["text"] = "PRIVATE_SENTINEL"
        raw["cases"][0]["trace"] = {"generator": {"requested_model": "test-model", "request_id": "PRIVATE_SENTINEL"}}
        raw["cases"][0]["issues"].append("PRIVATE_SENTINEL")
        raw["cases"][0]["id"] = "<script>alert(1)</script>"
        path = self.output / "source.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        for opt, target in ((False, "anonymous"), (True, "identified")):
            with self.subTest(include_identifiers=opt):
                pack = convert(path, self.output / target, include_identifiers=opt)
                for kind in ("html", "json"):
                    self.assertNotIn("PRIVATE_SENTINEL", self.read(target, kind))
                report_html = self.read(target, "html")
                self.assertNotIn("<script>", report_html)
                self.assertEqual("&lt;script&gt;" in report_html, opt)
                self.assertEqual("refund-policy#1" in self.read(target), opt)
                self.assertEqual("test-model" in self.read(target), opt)
                self.assertIn("unrecognized_issue", pack["cases"][0]["issues"])

    def test_failed_result_can_be_rendered_without_hiding_verdict(self):
        for options, expected in (((), 0), (("--fail-on-nonpass",), 1)):
            with self.subTest(options=options):
                result = self.invoke("build", BEFORE, "--output-dir", self.output / "report", *options)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual(json.loads(self.read("report"))["verdict"], "fail")

    def test_execution_error_distinct_from_failed_tests(self):
        raw = {"schema_version": 1, "mode": "live_rag", "manifest": {}, "metrics": {"passed": False},
               "cases": [], "error_type": "PRIVATE_SENTINEL"}
        path = self.output / "source.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        result = self.invoke("build", path, "--output-dir", self.output / "error", "--fail-on-nonpass")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(self.read("error"))["verdict"], "error")
        self.assertIn("No test outcome", self.read("error", "html"))
        self.assertNotIn("PRIVATE_SENTINEL", self.read("error"))

    def test_invalid_inputs_are_rejected_without_writing_outputs(self):
        for garbage in ('{"schema_version":1,"schema_version":2}', '{"rate":NaN}', '[]', '{malformed'):
            with self.subTest(garbage=garbage):
                path = self.output / "source.json"
                path.write_text(garbage, encoding="utf-8")
                result = self.invoke("build", path, "--output-dir", self.output / "bad")
                self.assertEqual(result.returncode, 2)
                self.assertFalse((self.output / "bad").exists())
        for field, value in (("schema_version", 2), ("mode", []), ("cases", []),
                             ("metrics", {"passed": False})):
            with self.subTest(field=field):
                raw, digest = read_report(AFTER)
                raw[field] = value
                with self.assertRaises(EvidenceError):
                    build_pack(raw, digest)

    def test_case_totals_inconsistent_with_result(self):
        raw, digest = read_report(AFTER)
        raw["metrics"]["cases_passed"] = 0
        with self.assertRaisesRegex(EvidenceError, "case counts"):
            build_pack(raw, digest)

    def test_input_report_is_not_overwritten(self):
        path = self.output / "report.json"
        source = AFTER.read_bytes()
        path.write_bytes(source)
        with self.assertRaisesRegex(EvidenceError, "overwrite"):
            convert(path, self.output)
        self.assertEqual(path.read_bytes(), source)

    def test_declared_commit_requires_full_hash(self):
        result = self.invoke("build", AFTER, "--output-dir", self.output / "pass", "--source-commit", "a" * 40)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.read("pass"))["source"]["declared_commit"], "a" * 40)
        self.assertIn("Declared source commit", self.read("pass", "html"))
        result = self.invoke("build", AFTER, "--output-dir", self.output / "bad", "--source-commit", "abc123")
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.output / "bad").exists())

    def test_judge_calibration_is_not_a_rag_end_to_end_test(self):
        raw = {"schema_version": 1, "mode": "live_judge_calibration", "manifest": {},
               "metrics": {"passed": False, "count": 1, "matched": 0, "agreement": 0, "false_support": 1},
               "cases": [{"id": "calibration-1", "expected": "unsupported", "observed": "supported"}]}
        report = build_pack(raw, "b" * 64)
        self.assertEqual(report["source"]["scope"], "judge_calibration")
        self.assertEqual(report["cases"][0]["status"], "fail")
        self.assertNotIn("faithfulness", report["metrics"])

    def test_demo_has_linked_reports_for_all_four_importers_and_no_key(self):
        demo_dir = self.output / "demo"
        result = self.invoke("demo", "--output-dir", demo_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        landing = (demo_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("30 calendar days", landing)
        self.assertIn("14 calendar days", landing)
        for name, verdict in (("before", "fail"), ("after", "pass")):
            self.assertIn(f'href="{name}/report.html"', landing)
            self.assertTrue((demo_dir / name / "report.html").is_file())
            pack = json.loads((demo_dir / name / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(pack["verdict"], verdict)
            self.assertEqual(pack["cases"][0]["id"], "refund-window")
        for name, evaluator, verdict, statuses in (
            ("deepeval", "DeepEval", "fail", ["pass", "fail"]),
            ("promptfoo", "Promptfoo", "fail", ["pass", "fail"]),
            ("pytest", "pytest", "error", ["pass", "fail", "error", "skip"]),
        ):
            with self.subTest(name=name):
                for kind in ("html", "json"):
                    self.assertIn(f'href="{name}/report.{kind}"', landing)
                    self.assertTrue((demo_dir / name / f"report.{kind}").is_file())
                pack = json.loads((demo_dir / name / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(pack["source"]["evaluator"], evaluator)
                self.assertEqual(pack["verdict"], verdict)
                self.assertEqual([case["status"] for case in pack["cases"]], statuses)
