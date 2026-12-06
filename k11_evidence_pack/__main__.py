"""Command-line entry point for K11 AI Evidence Pack."""

import argparse
import sys
from pathlib import Path

from .demo import demo
from .importers import FORMATS
from .report import EvidenceError, convert


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    render = commands.add_parser("build", help="convert an existing eval or test export")
    render.add_argument("report", type=Path, help="K11 RAG Eval, DeepEval, Promptfoo JSON, or pytest JUnit XML")
    render.add_argument("--input-format", choices=FORMATS, default="auto", help="source format (default: auto-detect)")
    render.add_argument("--output-dir", type=Path, default=Path("evidence-output"))
    render.add_argument("--include-identifiers", action="store_true", help="include case and check labels; also chunk and model labels for RAG Eval")
    render.add_argument("--source-commit", help="record the evaluated revision as a user-declared full Git hash")
    render.add_argument("--fail-on-nonpass", action="store_true", help="return 1 for FAIL or 2 for ERROR after writing both reports")
    example = commands.add_parser("demo", help="generate the offline demo and reports for all four importers")
    example.add_argument("--output-dir", type=Path, default=Path("demo-output"))
    example.add_argument("--rag-eval-dir", type=Path, help="rerun the synthetic demo against a trusted local K11 RAG Eval checkout")
    args = parser.parse_args(argv)

    try:
        if args.command == "demo":
            demo(args.output_dir, rag_eval_dir=args.rag_eval_dir)
            print(f"Wrote offline demo: {args.output_dir / 'index.html'}")
            return 0
        pack = convert(args.report, args.output_dir, include_identifiers=args.include_identifiers,
                       source_commit=args.source_commit, input_format=args.input_format)
        print(f"{pack['verdict'].upper()}: wrote HTML and JSON evidence.")
        if args.fail_on_nonpass:
            return {"pass": 0, "fail": 1, "error": 2}[pack["verdict"]]
        return 0
    except EvidenceError as error:
        print(f"Evidence Pack: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("Evidence Pack: could not read or write evidence.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
