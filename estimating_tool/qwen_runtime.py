"""CPU-only, offline runtime for the Qwen3-VL local vision model."""

from __future__ import annotations

import copy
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
from estimating_tool.plan_preprocessing import MAX_PREPARED_IMAGE_SIDE


MODEL_REPOSITORY = "Qwen/Qwen3-VL-2B-Instruct"
MODEL_REVISION = "89644892e4d85e24eaac8bacfd4f463576704203"
MODEL_VERSION = f"Qwen3-VL-2B-Instruct@{MODEL_REVISION[:12]}"
DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parent.parent / "models" / "qwen3-vl-2b-instruct"
)
_MAX_NEW_TOKENS = 1024
_MAX_OBSERVATIONS = 12


def _has_fast_cpu_bfloat16(torch_module: object) -> bool:
    detector = getattr(
        getattr(torch_module, "cpu", None),
        "_is_avx512_bf16_supported",
        None,
    )
    return callable(detector) and bool(detector())


def _json_array_status(response: str) -> tuple[int, bool]:
    array_start = response.find("[")
    if array_start < 0:
        return 0, False

    observation_count = 0
    object_depth = 0
    in_string = False
    escaped = False
    for character in response[array_start + 1 :]:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character == "{":
            object_depth += 1
        elif character == "}":
            if object_depth:
                object_depth -= 1
                if object_depth == 0:
                    observation_count += 1
        elif character == "]" and object_depth == 0:
            return observation_count, True

    return observation_count, False


class Qwen3VLRuntime:
    """Local Qwen3-VL inference using weights already present on disk.

    The runtime never downloads weights or plan data. Model files must first
    be provisioned with ``python -m tools.download_local_model``.
    """

    model_version = MODEL_VERSION
    network_access_disabled = True

    def __init__(self, model_path: Path = DEFAULT_MODEL_PATH) -> None:
        self._model_path = model_path
        if not (model_path / "config.json").is_file() or not (
            model_path / "model.safetensors"
        ).is_file():
            raise LocalModelUnavailableError(
                "The local Qwen3-VL model files are missing. Run "
                "'python -m tools.download_local_model' while online, then retry."
            )

        try:
            import torch
            from transformers import (
                AutoProcessor,
                GenerationConfig,
                Qwen3VLForConditionalGeneration,
            )
        except ImportError as error:
            raise LocalModelUnavailableError(
                "Local AI dependencies are missing. Install them with "
                "'python -m pip install -r requirements-local-ai.txt'."
            ) from error

        inference_dtype = (
            torch.bfloat16
            if _has_fast_cpu_bfloat16(torch)
            else torch.float32
        )
        try:
            self._generation_config = copy.deepcopy(
                GenerationConfig.from_pretrained(
                    str(model_path),
                    local_files_only=True,
                )
            )
            self._generation_config.do_sample = False
            self._generation_config.temperature = None
            self._generation_config.top_p = None
            self._generation_config.top_k = None
            self._processor = AutoProcessor.from_pretrained(
                str(model_path),
                local_files_only=True,
                trust_remote_code=False,
            )
            self._model = Qwen3VLForConditionalGeneration.from_pretrained(
                str(model_path),
                local_files_only=True,
                trust_remote_code=False,
                dtype=inference_dtype,
                generation_config=self._generation_config,
            ).cpu()
            self._model.eval()
        except ImportError as error:
            raise LocalModelUnavailableError(
                "Local AI dependencies are incomplete. Install them with "
                "'python -m pip install -r requirements-local-ai.txt'."
            ) from error
        except (OSError, RuntimeError, ValueError) as error:
            raise LocalModelUnavailableError(
                f"Could not load the local Qwen3-VL model: {error}"
            ) from error
        self._torch = torch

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
            image.thumbnail(
                (MAX_PREPARED_IMAGE_SIDE, MAX_PREPARED_IMAGE_SIDE),
                Image.Resampling.LANCZOS,
            )

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": image},
                    {
                        "type": "text",
                        "text": _EXTRACTION_PROMPT,
                    },
                ],
            }
        ]
        inputs = self._processor.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
        ).to("cpu")
        if time.monotonic() >= deadline:
            raise LocalModelTimeoutError(
                "Local vision processing exceeded its time limit before generation."
            )

        (
            stopping_criteria,
            deadline_criteria,
            observation_limit_criteria,
        ) = self._make_stopping_criteria(
            deadline,
            inputs["input_ids"].shape[1],
        )
        with self._torch.inference_mode():
            generated_ids = self._model.generate(
                **inputs,
                generation_config=self._generation_config,
                max_new_tokens=_MAX_NEW_TOKENS,
                stopping_criteria=stopping_criteria,
            )
        if deadline_criteria.expired or time.monotonic() >= deadline:
            raise LocalModelTimeoutError(
                "Local vision processing exceeded its time limit."
            )

        prompt_length = inputs["input_ids"].shape[1]
        generated_text = self._processor.batch_decode(
            generated_ids[:, prompt_length:],
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )[0]
        if observation_limit_criteria.limit_reached:
            generated_text = _close_json_array(generated_text)
        return parse_observation_response(generated_text)

    def _make_stopping_criteria(self, deadline: float, prompt_length: int):
        from transformers import StoppingCriteria, StoppingCriteriaList

        torch = self._torch
        tokenizer = self._processor.tokenizer

        class DeadlineStoppingCriteria(StoppingCriteria):
            expired = False

            def __call__(self, input_ids, scores, **kwargs):
                self.expired = time.monotonic() >= deadline
                return torch.BoolTensor(
                    [self.expired] * input_ids.shape[0],
                    device=input_ids.device,
                )

        class ObservationLimitStoppingCriteria(StoppingCriteria):
            limit_reached = False

            def __call__(self, input_ids, scores, **kwargs):
                should_stop = []
                all_limited = True
                for sequence in input_ids:
                    response = tokenizer.decode(
                        sequence[prompt_length:].tolist(),
                        skip_special_tokens=True,
                    )
                    count, is_complete = _json_array_status(response)
                    limited = count >= _MAX_OBSERVATIONS and not is_complete
                    should_stop.append(limited or is_complete)
                    all_limited = all_limited and limited
                self.limit_reached = all_limited
                return torch.BoolTensor(
                    should_stop,
                    device=input_ids.device,
                )

        deadline_criterion = DeadlineStoppingCriteria()
        observation_limit_criteria = ObservationLimitStoppingCriteria()
        return (
            StoppingCriteriaList(
                [deadline_criterion, observation_limit_criteria]
            ),
            deadline_criterion,
            observation_limit_criteria,
        )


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
    return tuple(unique_observations)


def _close_json_array(response: str) -> str:
    content = response.rstrip()
    if content.endswith(","):
        content = content[:-1].rstrip()
    return f"{content}]"


_EXTRACTION_PROMPT = """Inspect this residential construction plan page. Extract only
measurements, spacing, pitch, openings, quantities, and material callouts that
are explicitly visible and legible. Do not infer missing values, derive
dimensions from scale, calculate material takeoffs, or make structural-design
decisions. Use US customary units only.

Return no more than 12 distinct observations. Prioritize principal building
dimensions, wall heights, stud spacing, roof pitch, major openings, and explicit
material or quantity callouts. Omit repeated dimensions, room names, title-block
text, and symbol references. Keep each evidence_note to one short phrase of at
most 8 words.
Return ONLY a JSON array. Each object must contain:
- observation_type: one of dimension, spacing, pitch, opening, quantity, material_callout
- value: a visible number or text callout
- unit: one of ft, in, ft², ft³, yd³, lb, BF, linear ft, pieces, sheets; use null only for material_callout
- confidence: your self-assessed number from 0 to 1
- evidence_note: brief description of the visible label or evidence
Do not output source_region; coordinates are optional and not required by this runtime.
Do not include source_page or model_version; the application supplies those.
Do not add markdown, comments, or explanatory prose. Return [] when nothing
can be read confidently. Every candidate requires estimator review; your
confidence value is not calibrated."""
