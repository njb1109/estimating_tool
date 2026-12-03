"""CPU-only, offline runtime for the Qwen3-VL local vision model."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Mapping

from PIL import Image, ImageOps

from estimating_tool.model_adapter import (
    LocalModelTimeoutError,
    LocalModelUnavailableError,
    ModelOutputValidationError,
)


MODEL_REPOSITORY = "OpenVINO/Qwen3-VL-2B-Instruct-int4-ov"
MODEL_REVISION = "f7fb2837b4729a3d322bf33eb285872511d6cd08"
MODEL_VERSION = f"Qwen3-VL-2B-Instruct-int4-ov@{MODEL_REVISION[:12]}"
DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "qwen3-vl-2b-instruct-int4-ov"
)
_MAX_NEW_TOKENS = 512
_MAX_OBSERVATIONS = 8


class _DeadlineStreamer:
    def __init__(self, deadline: float) -> None:
        self.deadline = deadline
        self.expired = False

    def __call__(self, _: str) -> bool:
        self.expired = time.monotonic() >= self.deadline
        return self.expired


class Qwen3VLRuntime:
    """CPU inference using the pinned, INT4 OpenVINO Qwen3-VL model.

    The runtime never downloads weights or plan data. Model files must first
    be provisioned with ``python -m tools.download_local_model``.
    """

    model_version = MODEL_VERSION
    network_access_disabled = True

    def __init__(self, model_path: Path = DEFAULT_MODEL_PATH) -> None:
        self._model_path = model_path
        required_files = (
            "config.json",
            "openvino_language_model.xml",
            "openvino_vision_embeddings_model.xml",
            "openvino_vision_embeddings_merger_model.xml",
        )
        if any(not (model_path / filename).is_file() for filename in required_files):
            raise LocalModelUnavailableError(
                "The local INT4 OpenVINO Qwen3-VL model files are missing. Run "
                "'python -m tools.download_local_model' while online, then retry."
            )

        try:
            import numpy as np
            import openvino as ov
            import openvino_genai
        except ImportError as error:
            raise LocalModelUnavailableError(
                "OpenVINO GenAI dependencies are missing. Install them with "
                "'python -m pip install -r requirements-local-ai.txt'."
            ) from error

        try:
            self._numpy = np
            self._openvino = ov
            self._openvino_genai = openvino_genai
            self._pipeline = openvino_genai.VLMPipeline(str(model_path), "CPU")
        except (OSError, RuntimeError, ValueError, MemoryError) as error:
            raise LocalModelUnavailableError(
                f"Could not load the local INT4 OpenVINO Qwen3-VL model: {error}"
            ) from error

    def extract_observations(
        self,
        image_path: Path,
        timeout_seconds: float,
    ) -> tuple[Mapping[str, object], ...]:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive finite number.")
        if not image_path.is_file():
            raise FileNotFoundError(f"Prepared page image does not exist: {image_path}")

        deadline = time.monotonic() + timeout_seconds
        with Image.open(image_path) as source_image:
            image = ImageOps.exif_transpose(source_image).convert("RGB")
        history = self._openvino_genai.ChatHistory()
        history.append({"role": "user", "content": _EXTRACTION_PROMPT})
        generation_config = self._openvino_genai.GenerationConfig()
        generation_config.do_sample = False
        generation_config.max_new_tokens = _MAX_NEW_TOKENS
        streamer = _DeadlineStreamer(deadline)

        image_tensor = self._openvino.Tensor(
            self._numpy.array(image, copy=True)
        )
        result = self._pipeline.generate(
            history,
            images=[image_tensor],
            generation_config=generation_config,
            streamer=streamer,
        )
        if streamer.expired or time.monotonic() >= deadline:
            raise LocalModelTimeoutError(
                "Local vision processing exceeded its time limit."
            )

        if not result.texts:
            raise ModelOutputValidationError(
                "The local OpenVINO model returned no response."
            )
        return parse_observation_response(result.texts[0])


def parse_observation_response(
    response: str,
) -> tuple[Mapping[str, object], ...]:
    """Parse a JSON array from model output; reject prose and partial JSON."""
    content = response.strip()
    if content.startswith("```"):
        lines = content.splitlines()
        if len(lines) < 2:
            raise ModelOutputValidationError(
                "The local model returned an incomplete JSON code block."
            )
        body_lines = lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]
        content = "\n".join(body_lines).strip()

    try:
        decoded = json.loads(content)
    except json.JSONDecodeError as error:
        raise ModelOutputValidationError(
            "The local model did not return valid JSON observations."
        ) from error

    if not isinstance(decoded, list):
        raise ModelOutputValidationError(
            "The local model response must be a JSON array."
        )
    if any(not isinstance(item, dict) for item in decoded):
        raise ModelOutputValidationError(
            "Every local model observation must be a JSON object."
        )
    unique_observations = []
    seen_observations = set()
    for observation in decoded:
        identity = json.dumps(
            observation,
            sort_keys=True,
            separators=(",", ":"),
        )
        if identity not in seen_observations:
            seen_observations.add(identity)
            unique_observations.append(observation)
    if len(unique_observations) > _MAX_OBSERVATIONS:
        raise ModelOutputValidationError(
            f"The local model returned more than {_MAX_OBSERVATIONS} observations."
        )
    return tuple(unique_observations)


_EXTRACTION_PROMPT = """Inspect this residential construction plan page. Extract only
measurements, spacing, pitch, openings, quantities, and material callouts that
are explicitly visible and legible. Do not infer missing values, derive
dimensions from scale, calculate material takeoffs, or make structural-design
decisions. Use US customary units only.

Return no more than 8 distinct observations. Prioritize principal building
dimensions, wall heights, stud spacing, roof pitch, major openings, and explicit
material or quantity callouts. Omit repeated dimensions, room names, title-block
text, and symbol references. Do not treat abbreviations such as "O.C." as
material callouts. Keep each evidence_note to one short phrase of at most 8
words.
Return ONLY a JSON array. Each object must contain:
- observation_type: one of dimension, spacing, pitch, opening, quantity, material_callout
- value: a visible number or text callout
- unit: one of ft, in, ft², ft³, yd³, lb, BF, linear ft, pieces, sheets; for material_callout, unit must be null
- confidence: your self-assessed number from 0 to 1
- evidence_note: brief description of the visible label or evidence
Do not output source_region; coordinates are optional and not required by this runtime.
Do not include source_page or model_version; the application supplies those.
Do not add markdown, comments, or explanatory prose. Return [] when nothing
can be read confidently. Every candidate requires estimator review; your
confidence value is not calibrated."""
