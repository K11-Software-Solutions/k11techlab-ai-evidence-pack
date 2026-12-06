# K11 AI Evidence Pack

Turn [K11 RAG Eval](https://github.com/K11-Software-Solutions/k11techlab-rag-eval), DeepEval, Promptfoo, and pytest results into a standalone HTML report and a JSON evidence pack. The pack records the source, case outcomes, and input fingerprint. It does not run an evaluation, recompute model-quality scores, or authorize a release.

## Try the four-importer demo

Start with the [user manual](docs/user-manual.md) or watch the [narrated walkthrough (MP4)](docs/media/k11-ai-evidence-pack-walkthrough.mp4). A [caption file](docs/media/k11-ai-evidence-pack-walkthrough.vtt) and [transcript](docs/video-transcript.md) are also available.

The [sample demo bundle](docs/demo) is committed to the repo. From a clone, open `docs/demo/index.html` in a browser. GitHub shows the source of HTML files rather than running them, so use a local browser to explore the interactive report details.

| Importer | What to inspect | HTML | JSON |
| --- | --- | --- | --- |
| K11 RAG Eval | A 30-day answer fails even with the right citation; the corrected 14-day answer passes. | [Before](docs/demo/before/report.html), [after](docs/demo/after/report.html) | [Before](docs/demo/before/report.json), [after](docs/demo/after/report.json) |
| DeepEval | A failed metric scores 0 against a threshold of 1. | [HTML](docs/demo/deepeval/report.html) | [JSON](docs/demo/deepeval/report.json) |
| Promptfoo | An `equals` assertion rejects the incorrect answer. | [HTML](docs/demo/promptfoo/report.html) | [JSON](docs/demo/promptfoo/report.json) |
| pytest | A passing test, a failed assertion, a setup error, and a skip stay distinct. | [HTML](docs/demo/pytest/report.html) | [JSON](docs/demo/pytest/report.json) |

[![Screenshot of the offline sample gallery for K11 RAG Eval, DeepEval, Promptfoo, and pytest](docs/media/demo-overview.png)](docs/media/demo-overview.png)

To regenerate the demo rather than open the committed files:

Requires Python 3.11 or newer. From the repository root:

```console
python -m k11_evidence_pack demo
```

Open `demo-output/index.html` in a browser. The RAG example uses bundled output from K11 RAG Eval v0.1.1's `refund-window` smoke case and pre-labeled judgments. The other examples are bundled synthetic exports in the same refund-policy scenario. No API key, package installation, network, or live chatbot is needed.

To rerun the two evaluations instead of using the bundled snapshots, point at a trusted local checkout of [K11 RAG Eval v0.1.1](https://github.com/K11-Software-Solutions/k11techlab-rag-eval/tree/v0.1.1):

```console
python -m k11_evidence_pack demo --rag-eval-dir ../k11techlab-rag-eval
```

This invokes the local RAG Eval runner twice in offline mode; the other three examples still use the bundled exports. The before run must exit `1` and the after run must exit `0`. Only use this option with the synthetic upstream dataset; the demo intentionally displays synthetic answer text that ordinary reports omit. To match the bundled hashes exactly, use a checkout with LF line endings (`git -c core.autocrlf=false clone ...`). The hashes reflect the exact input bytes.

## Convert a real evaluation

```console
python -m k11_evidence_pack build rag-results.json --output-dir evidence-output
```

The same builder accepts all four sources and writes `report.html` and `report.json` in the chosen directory. The HTML works offline. Use `--input-format rag-eval|deepeval|promptfoo|pytest` to override auto-detection; choose one format per invocation.

| Source | Input | Example command |
| --- | --- | --- |
| K11 RAG Eval | Schema v1 JSON from `--report` or the action's `report-json` output | `python -m k11_evidence_pack build rag-results.json` |
| DeepEval | [Saved test-run JSON](https://deepeval.com/docs/evaluation-flags-and-configs), such as `test_run_<timestamp>.json` | `python -m k11_evidence_pack build test_run_20261206_120000.json --input-format deepeval` |
| Promptfoo | [Evaluation JSON export](https://www.promptfoo.dev/docs/configuration/outputs/#json-output) v3 | `python -m k11_evidence_pack build promptfoo-results.json --input-format promptfoo` |
| pytest | [JUnit XML](https://docs.pytest.org/en/stable/how-to/output.html#creating-junitxml-format-files) from `--junitxml` | `python -m k11_evidence_pack build chatbot-tests.xml --input-format pytest` |

See the [user manual](docs/user-manual.md#3-generate-your-own-report) for export commands and the [report format](docs/report-format.md) for exactly what each adapter retains. Use a different output directory for each run if you want to keep all the reports.

- `--include-identifiers` carries supported case and check labels into the evidence (plus slice, chunk, and model labels for K11 RAG Eval). By default, reports use numbered aliases and omit those labels.
- `--source-commit` records the full Git revision of the system tested, when known. The Action equivalent is `source-commit`. This records the caller's declaration, not a verified attestation.
- `--fail-on-nonpass` propagates the evidence verdict after writing both files: `0` for **PASS**, `1` for **FAIL**, and `2` for **ERROR**. By default, all three convertible outcomes return `0`; malformed inputs or output failures return `2` regardless of this option.
- `python -m pip install .` optionally installs the `k11-evidence-pack` command. The uninstalled CLI has no third-party runtime dependencies.

## Use the GitHub Action

Place these steps in the same job. Use a GitHub-hosted runner such as `ubuntu-latest`. Pin reviewed commit SHAs for production workflows.

```yaml
permissions:
  contents: read

jobs:
  rag-eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: K11-Software-Solutions/k11techlab-rag-eval@v0.1.1
        id: rag
      - uses: K11-Software-Solutions/k11techlab-ai-evidence-pack@v0.1.0
        if: ${{ !cancelled() && steps.rag.outputs.report-json != '' }}
        with:
          report-file: ${{ steps.rag.outputs.report-json }}
```

K11 RAG Eval still owns the quality gate: a failed evaluation stays failed even when the Pack runs afterward. The Pack uploads an artifact named `k11-ai-evidence-pack` with both reports for seven days. Give `artifact-name` a unique value per matrix entry. `report-html` and `report-json` outputs are runner paths; use `artifact-id` to identify the archive outside the job.

For the other tools, pass the local export path as `report-file` and optionally set `input-format`. Existing workflows using the `report-json` input still work. Do not set both inputs on one step.

Generated reports may still reveal failure patterns and dataset fingerprints. Review the content and repository access before sharing. The Action does not send evidence to a model provider or post it on a pull request.

## Verify locally

```console
python -m unittest discover -s tests -v
```
