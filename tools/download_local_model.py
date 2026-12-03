"""Download the pinned Qwen3-VL weights for local, offline inference."""

from __future__ import annotations

import argparse
from pathlib import Path

from estimating_tool.qwen_runtime import (
    DEFAULT_MODEL_PATH,
    MODEL_REPOSITORY,
    MODEL_REVISION,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download the pinned local vision model. Plan data is not uploaded."
    )
    parser.add_argument(
        "--destination",
        type=Path,
        default=DEFAULT_MODEL_PATH,
        help=(
            "Local model directory "
            "(default: models/qwen3-vl-2b-instruct-int4-ov)."
        ),
    )
    args = parser.parse_args()

    try:
        from huggingface_hub import snapshot_download
    except ImportError as error:
        raise SystemExit(
            "Install local AI dependencies first: "
            "python -m pip install -r requirements-local-ai.txt"
        ) from error

    args.destination.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=MODEL_REPOSITORY,
        revision=MODEL_REVISION,
        local_dir=str(args.destination),
    )
    print(f"Model weights are ready locally at: {args.destination}")
    print("Inference uses local files only; plan images are not sent to the model host.")


if __name__ == "__main__":
    main()
