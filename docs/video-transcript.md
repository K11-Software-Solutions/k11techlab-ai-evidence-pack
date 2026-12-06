# K11 AI Evidence Pack Walkthrough

[Watch the video](media/k11-ai-evidence-pack-walkthrough.mp4) or use the [WebVTT captions](media/k11-ai-evidence-pack-walkthrough.vtt).

## 00:00 | Four importers, one evidence format

K11 AI Evidence Pack turns results from four tools into the same report format. All these examples use a synthetic refund chatbot. No API key is needed.

## 00:13 | The right source, the wrong answer

K11 RAG Eval compares two answers against the same source. The policy says 14 days. The 30 day answer contradicts it, even with the right citation. The corrected answer passes.

## 00:30 | Read a metric score against its threshold

DeepEval preserves the metric judgment. The wrong refund answer scores zero against a threshold of one.

## 00:38 | Find the assertion that failed

Promptfoo preserves the assertion result. Expand the failed case and look for the equals check.

## 00:46 | A setup error is not a failed assertion

The pytest import keeps passes, assertion failures, setup errors, and skips separate. The setup error takes precedence in the overall verdict.

## 00:58 | Open HTML or use the same JSON format

Every example has an HTML report for review and a JSON file for automation. Open the included gallery, or use the build command with your own saved results.
