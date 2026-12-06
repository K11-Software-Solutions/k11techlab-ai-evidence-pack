# Evidence report format

The Pack always writes `report.html` and `report.json` with the shared report layout and Pack `schema_version: 1`. `source.schema_version` is independent: `1` for K11 RAG Eval, `3` for Promptfoo, and `null` if the source has no version field (DeepEval or pytest).

| Importer | Accepted format | Retained evidence |
| --- | --- | --- |
| `rag-eval` | K11 RAG Eval `schema_version: 1`: offline replay, live RAG, and judge calibration. | Existing metrics, claims, calibration labels, issues, and dataset fingerprints. |
| `deepeval` | Saved TestRun JSON with `testCases` and/or `conversationalTestCases`, including a `testRunData` wrapper. | Case outcomes, duration, and case-level metric statuses, scores and thresholds. Non-flaky metric errors are case errors; an unjudged case is skipped. Trace spans and SQLite exports are not imported. |
| `promptfoo` | v3 complete evaluation JSON with row data at `results.results`. | One case per exported execution row, with score, latency, and assertion component results when present. Provider execution errors are separate from assertion failures. CSV, JSONL and table-only exports are not imported. |
| `pytest` | Native `pytest --junitxml` with a `testsuite` or `testsuites` root. | One case per `testcase`, with duration and pass/fail/error/skip. Expected failures marked `<skipped>` count as skips. DTDs are rejected. |

| Pack field | Meaning |
| --- | --- |
| `source` | Evaluator name, source schema version, input-file SHA-256, mode, scope, and any corpus, case or replay fingerprints reported by the evaluator. Optional `declared_commit` is supplied by the caller and is not verified against the report. |
| `verdict` | `pass`, `fail`, or `error`. In external imports, execution errors take precedence over failures, then passes. No recorded outcome (empty or all skipped) is `error`. Bad input is rejected without issuing a new pack. |
| `identifiers_included` | Whether original case, slice, evidence and model identifiers were opted in. Case aliases without opt-in are local to the report and are not stable across reordered runs. |
| `metrics` | Allowlisted RAG Eval counts/rates, or external case totals (`case_count`, `cases_passed`, `cases_failed`, `cases_errored`, `cases_skipped`). External counts come from imported rows, not upstream aggregate fields. |
| `cases` | RAG case findings or calibration labels; other formats provide `id`, `status`, standardized `issues`, and any available `checks`, `score`, or `duration_seconds`. `checks` hold source-native metric or assertion results. Scores and thresholds are not calibrated across tools. |

The RAG Eval converter still compares case totals with the recorded aggregate and labels a smoke run as one case. External imports use `scope: imported_run`; the input does not establish how comprehensively the chatbot was tested. An input hash identifies exact bytes, not the identity of the evaluator or whether the results are truthful. The pack does not attest to compliance, prompt quality, or the validity of a judge.

The allowlist excludes raw questions, model answers, retrieved text, judge reasons, provider error text, pytest tracebacks, captured logs, and unknown fields. Pass `--include-identifiers` only after reviewing labels for sensitive information; for example, a parameterized test name can contain an input value. The action does not rewrite or upload the original input. The upstream evaluator might upload its own export separately. Only the synthetic demo page deliberately displays answer text.
