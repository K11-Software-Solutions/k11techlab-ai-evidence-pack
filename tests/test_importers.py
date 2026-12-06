import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from k11_evidence_pack.report import EvidenceError, convert


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).with_name("fixtures")


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def read_pack(self, name, *, include_identifiers=False, input_format="auto"):
        path = FIXTURES / name
        output = self.directory / path.stem
        pack = convert(path, output, include_identifiers=include_identifiers, input_format=input_format)
        html = (output / "report.html").read_text(encoding="utf-8")
        raw = (output / "report.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw), pack)
        self.assertEqual(pack["source"]["report_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(pack["schema_version"], 1)
        self.assertNotIn("PRIVATE_", html + raw)
        self.assertIn('href="report.json"', html)
        return pack, html

    def test_deepeval_conversation_threshold_and_metric_errors(self):
        pack, html = self.read_pack("deepeval.json", include_identifiers=True)
        self.assertEqual(pack["source"]["evaluator"], "DeepEval")
        self.assertIsNone(pack["source"]["schema_version"])
        self.assertEqual(pack["verdict"], "error")
        self.assertEqual([case["status"] for case in pack["cases"]], ["fail", "error", "skip", "pass"])
        first = pack["cases"][0]["checks"][0]
        self.assertEqual((first["id"], first["score"], first["threshold"]), ("Exact match", 0.5, 0.8))
        self.assertEqual(pack["cases"][3]["checks"][1]["status"], "error")
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;b&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("Saved test run", html)

    def test_promptfoo_preserves_assertion_failure_distinct_from_provider_error(self):
        pack, html = self.read_pack("promptfoo.json")
        self.assertEqual(pack["source"]["schema_version"], 3)
        self.assertEqual(pack["source"]["evaluator"], "Promptfoo")
        self.assertEqual([case["status"] for case in pack["cases"]], ["pass", "fail", "error"])
        self.assertEqual(pack["cases"][1]["duration_seconds"], 0.127)
        self.assertEqual(pack["cases"][1]["checks"][0]["id"], "check-01")
        self.assertNotIn("grounded answer", html)
        self.assertIn("Cases with errors", html)
        self.assertNotIn("Faithfulness", html)

    def test_pytest_without_plugins_preserves_four_outcomes(self):
        pack, html = self.read_pack("pytest.xml", input_format="pytest", include_identifiers=True)
        self.assertEqual(pack["source"]["mode"], "pytest_junit")
        self.assertEqual([case["status"] for case in pack["cases"]], ["pass", "fail", "error", "skip"])
        self.assertEqual(pack["cases"][0]["id"], "test_chatbot.test_grounded")
        self.assertEqual(pack["metrics"], {"case_count": 4, "cases_passed": 1, "cases_failed": 1,
                                           "cases_errored": 1, "cases_skipped": 1})
        self.assertIn("JUnit XML suite", html)
        self.assertIn("Test execution error", html)

    def convert_text(self, text, format="auto", *, encoding="utf-8"):
        path = self.directory / "source.data"
        path.write_bytes(text.encode(encoding))
        return convert(path, self.directory / "output", input_format=format)

    def test_no_tests_and_all_skipped_do_not_pass(self):
        for report in ('<testsuites/>', '<testsuite><testcase name="skip"><skipped/></testcase></testsuite>',
                       '{"testRunData":{"testCases":[]}}', '{"version":3,"results":{"results":[]}}'):
            with self.subTest(report=report):
                pack = self.convert_text(report)
                self.assertEqual(pack["verdict"], "error")
                self.assertIn("not a pass", pack["note"])

    def test_nested_suite_and_utf16_autodetection(self):
        xml = '\n<testsuites xmlns="urn:junit"><testsuite><testsuite><testcase name="ok"/></testsuite></testsuite></testsuites>'
        pack = self.convert_text(xml, encoding="utf-16")
        self.assertEqual(pack["verdict"], "pass")
        self.assertEqual(pack["metrics"]["case_count"], 1)

    def test_rejects_dtd_for_both_xml_encodings(self):
        xml = '<!DOCTYPE testsuite [<!ENTITY boom "SECRET">]><testsuite><testcase name="&boom;"/></testsuite>'
        for encoding in ("utf-8", "utf-16"):
            with self.subTest(encoding=encoding), self.assertRaisesRegex(EvidenceError, "DTD"):
                self.convert_text(xml, encoding=encoding)

    def test_rejects_unknown_malformed_or_mismatched_formats(self):
        invalid = (
            ('<task/>', "auto"), ('<testsuite>', "pytest"), ('{"testCases":{}}', "auto"),
            ('{"schema_version":1,"verdict":"pass"}', "auto"), ('{"version":7,"results":{"results":[]}}', "auto"),
            ('{"conversationalTestCases":[]}', "promptfoo"),
            ('{"testCases":[{"success":true,"runDuration":1e400}]}', "deepeval"),
            ('{"testCases":[],"version":3,"results":{"results":[]}}', "auto"),
        )
        for example, fmt in invalid:
            with self.subTest(example=example), self.assertRaises(EvidenceError):
                self.convert_text(example, fmt)
        self.assertFalse((self.directory / "output").exists())

    def test_cli_nonpass_options_including_failed_without_errors(self):
        source = self.directory / "test.xml"
        source.write_text('<testsuite><testcase name="fail"><failure/></testcase></testsuite>', encoding="utf-8")
        for report, flags, expected in ((source, (), 0), (source, ("--fail-on-nonpass",), 1),
                                        (FIXTURES / "pytest.xml", ("--fail-on-nonpass",), 2)):
            with self.subTest(report=report, flags=flags):
                args = [sys.executable, "-m", "k11_evidence_pack", "build", str(report),
                        "--input-format", "pytest", "--output-dir", str(self.directory / "out"), *flags]
                process = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=10)
                self.assertEqual(process.returncode, expected, process.stderr)
                self.assertTrue((self.directory / "out" / "report.html").is_file())
