"""Run plan preprocessing and local vision extraction from the command line."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from estimating_tool.plan_analysis import analyze_plan_files
from estimating_tool.qwen_runtime import DEFAULT_MODEL_PATH


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract unconfirmed measurement candidates locally from plan files."
    )
    parser.add_argument("plans", nargs="+", type=Path, help="PDF, PNG, or JPEG plan files.")
    parser.add_argument(
        "--model-path",
        type=Path,
        default=DEFAULT_MODEL_PATH,
        help="Directory containing the locally provisioned INT4 OpenVINO model.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=300.0,
        help="Maximum inference time per page in seconds.",
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="estimating-tool-pages-") as temp_dir:
        try:
            result = analyze_plan_files(
                args.plans,
                Path(temp_dir),
                model_path=args.model_path,
                timeout_seconds=args.timeout_seconds,
            )
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 2

    output = {
        "candidates": [
            {
                "observation_type": candidate.observation_type.value,
                "value": candidate.value,
                "unit": candidate.unit.value if candidate.unit else None,
                "source_page": candidate.source_page,
                "source_region": (
                    {
                        "x0": candidate.source_region.x0,
                        "y0": candidate.source_region.y0,
                        "x1": candidate.source_region.x1,
                        "y1": candidate.source_region.y1,
                    }
                    if candidate.source_region
                    else None
                ),
                "confidence": candidate.confidence,
                "evidence_note": candidate.evidence_note,
                "model_version": candidate.model_version,
                "review_status": "Needs estimator confirmation",
            }
            for candidate in result.candidates
        ],
        "failures": [
            {
                "source": str(failure.source_path),
                "source_page": failure.source_page,
                "message": failure.message,
            }
            for failure in result.failures
        ],
    }
    print(json.dumps(output, indent=2))
    return 1 if result.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
