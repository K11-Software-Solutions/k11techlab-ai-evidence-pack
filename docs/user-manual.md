# K11 AI Evidence Pack User Manual

K11 AI Evidence Pack imports saved results from K11 RAG Eval, DeepEval, Promptfoo, or pytest. It produces standalone HTML for reviewers and normalized JSON for other tools. It does not call an LLM, rerun the checks, or make a release decision.

## 1. Open the Sample

From a clone of this repo, open `docs/demo/index.html` in your browser. The gallery, HTML reports, and JSON files work with no setup, network, or API key. GitHub displays HTML file source; use a local browser for the interactive view. For a guided tour, see the [narrated walkthrough](media/k11-ai-evidence-pack-walkthrough.mp4) or [transcript](video-transcript.md).

![Offline gallery of the four Evidence Pack importers](media/demo-overview.png)

| Importer | What to inspect | Sample files |
| --- | --- | --- |
| K11 RAG Eval | The before/after replays separate retrieval from claim grounding. | [Before HTML](demo/before/report.html), [before JSON](demo/before/report.json), [after HTML](demo/after/report.html), [after JSON](demo/after/report.json) |
| DeepEval | Open **Refund answer exceeds policy** to see the metric score of 0 and threshold of 1. | [HTML](demo/deepeval/report.html), [JSON](demo/deepeval/report.json) |
| Promptfoo | Open **Wrong 30-day answer** to see the failing `equals` assertion. | [HTML](demo/promptfoo/report.html), [JSON](demo/promptfoo/report.json) |
| pytest | The report shows one pass, one failed assertion, one setup error, and one skip. The setup error takes precedence in the overall verdict. | [HTML](demo/pytest/report.html), [JSON](demo/pytest/report.json) |

These are synthetic examples, not evidence from a live chatbot. Case and check labels are visible in the samples so you can follow along; real conversions hide them by default.

### RAG Eval before and after

![Before and after chatbot answers under the 14-day refund policy](media/chatbot-demo.png)

The demo uses synthetic, pre-labeled replays from the `refund-window` smoke case in K11 RAG Eval v0.1.1. Both replays retrieve the relevant policy. Only one gives the correct answer.

| What to compare | [Before](demo/before/report.html) | [After](demo/after/report.html) |
| --- | --- | --- |
| Chatbot answer | 30 calendar days | 14 calendar days |
| Verdict | FAIL | PASS |
| Retrieval recall@3 | 100% | 100% |
| Faithfulness | 50% (1 of 2 claims) | 100% (2 of 2 claims) |
| Flagged claim rate | 50% | 0% |
| Task completion | 0% | 100% |

Open **Case results** and expand `refund-window`. The before report shows that claim 1 was contradicted, even though its citation was in the retrieved context. The after report shows both claims were supported. This is why good retrieval does not guarantee a grounded answer.

## 2. Read a Report

1. Check the **scope** under the title. `Single-case smoke check` is not a full regression suite; `Judge calibration only` is not an end-to-end chatbot test.
2. Check the **verdict**. K11 RAG Eval supplies its own verdict. For other tools, the Pack summarizes the imported rows: any execution error takes precedence over failures, and failures take precedence over passes. Skips are counted separately. An empty or all-skipped run is reported as `ERROR`, not a pass.
3. Inspect **metrics** and **case results** together. A high aggregate can hide a failing case. `Not applicable` means the source metric was undefined, not zero.
4. Use **provenance** to identify the exact input bytes and compare the corpus, case data, and replay fingerprints when present. Hashes are not signatures or proof that the evaluation was correct.
5. Open **View JSON report** for the machine-readable version. See the [report format](report-format.md) for details.

## 3. Generate Your Own Report

You need Python 3.11 or newer and a supported upstream export. No third-party runtime packages are required to convert it.

```console
python -m k11_evidence_pack build rag-results.json --output-dir evidence-output
```

The input can be the upstream JSON from `run_rag_eval.py --report rag-results.json` or the RAG Eval GitHub Action. For the other tools:

| Source | How to export | What to pass to `build` |
| --- | --- | --- |
| DeepEval | Set `DEEPEVAL_RESULTS_FOLDER=reports` in the environment and run `deepeval test run tests/test_chatbot_eval.py`. Keep JSON storage enabled. From Python, versions that support it also accept `DisplayConfig(results_folder="reports")`. | The saved test-run file. Older versions may write timestamped JSON without a `.json` extension. |
| Promptfoo | Run `promptfoo eval --output promptfoo-results.json`. | `promptfoo-results.json`, a complete v3 JSON export, not CSV or JSONL. |
| pytest | Run `python -m pytest tests/test_chatbot.py --junitxml=chatbot-tests.xml`. | `chatbot-tests.xml`. No pytest export plugin is required. |

The importer recognizes the input from its contents. Use `--input-format deepeval`, `--input-format promptfoo`, or `--input-format pytest` to select one explicitly. Raw chatbot transcripts and already-converted Pack JSON are not inputs. Keep `report.html` and `report.json` together for offline browsing. To regenerate the bundled example:

```console
python -m k11_evidence_pack demo --output-dir docs/demo
```

| Option | When to use it |
| --- | --- |
| `--include-identifiers` | Preserve supported case and check labels, plus slice, chunk, and model labels for K11 RAG Eval. Review labels for sensitive content first. The synthetic sample opts in. |
| `--source-commit FULL_HASH` | Record a known evaluated revision as a caller-declared value. This is not verified against the report. |
| `--fail-on-nonpass` | Return `1` for a valid `FAIL` report or `2` for a valid `ERROR` report after writing the files. A `PASS` returns `0`. |

By default, any successfully converted report returns `0`, including a failed eval. Input and output errors return `2` regardless of options. Raw questions, answers, and judge reasons are not copied into either report. Review remaining metadata before sharing; the presence of a dataset fingerprint or a case failure can itself be sensitive.

## 4. Add It to CI

Follow the [workflow example in the README](../README.md#use-the-github-action). Generate the source export and run Evidence Pack in the same job. Use `report-file` for the local JSON or XML path. For K11 RAG Eval, pass the evaluator's `report-json` step output; older workflows using `report-json` as the Pack input still work. Keep a status condition that allows the Pack step after a failed evaluation when the export exists.

For example, after checkout and installing your own pytest dependencies, add these job steps:

```yaml
- name: Run chatbot tests
  run: python -m pytest tests/test_chatbot.py --junitxml=chatbot-tests.xml
- uses: K11-Software-Solutions/k11techlab-ai-evidence-pack@v0.1.0
  if: ${{ !cancelled() && hashFiles('chatbot-tests.xml') != '' }}
  with:
    report-file: chatbot-tests.xml
    input-format: pytest
```

In GitHub, open the completed workflow run and look under **Artifacts** for `k11-ai-evidence-pack` (or the name you set). Extract the archive before opening the HTML file. The artifact contains the HTML and JSON pack and is retained for seven days by the action. The upstream evaluator may upload its original report separately.

| Issue | What to check |
| --- | --- |
| GitHub cannot resolve the action | Check the `uses` reference and confirm that the calling repository's Actions policies permit the action. |
| No Pack artifact after a failed eval | Check that the evaluator wrote its report, that `id: rag` matches `steps.rag.outputs.report-json`, and that conditions permit the Pack step after a failure. |
| A report says `FAIL` but the converter exits `0` | Report conversion succeeded. Set `fail-on-nonpass: 'true'` in the action or use the CLI flag to propagate a non-pass. An upstream failed step still fails the workflow. |
| Case IDs show `case-001`, etc. | Report identifiers are hidden by default. Only turn them on for approved reports. Aliases are local to a report, not a durable case key. |

For a live presentation, start with the gallery and the source policy. Open RAG Eval's contradicted claim, DeepEval's failed metric, Promptfoo's failed assertion, and pytest's setup error. Close by opening any JSON version and pointing out the common source, verdict, and case fields. These synthetic samples are not release approvals.
