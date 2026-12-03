"""Vendor-neutral boundary for local vision runtimes."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Mapping, Protocol, Sequence

from estimating_tool.observations import (
    CandidateObservation,
    ObservationValidationError,
    validate_observation,
)
from estimating_tool.plan_preprocessing import PreparedPage


DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS = 300.0


class LocalModelUnavailableError(RuntimeError):
    """Raised by a runtime when its configured on-device model is unavailable."""


class LocalModelTimeoutError(TimeoutError):
    """Raised by a runtime when page analysis exceeds its time limit."""


class NetworkAccessNotDisabledError(RuntimeError):
    """Raised when a configured runtime does not guarantee offline inference."""


class PreparedPageUnavailableError(RuntimeError):
    """Raised when the prepared local page image cannot be read."""


class ModelOutputValidationError(ValueError):
    """Raised when runtime output is malformed or refers to another page/model."""


class LocalVisionRuntime(Protocol):
    """Interface implemented by a concrete on-device inference runtime.

    Implementations must honor ``timeout_seconds`` and must run inference with
    network access disabled. They receive only the prepared image path.
    """

    @property
    def model_version(self) -> str: ...

    @property
    def network_access_disabled(self) -> bool: ...

    def extract_observations(
        self,
        image_path: Path,
        timeout_seconds: float,
    ) -> object: ...


class LocalModelAdapter:
    """Run local inference and validate candidates before returning them."""

    def __init__(
        self,
        runtime: LocalVisionRuntime,
        timeout_seconds: float = DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive finite number.")
        if runtime.network_access_disabled is not True:
            raise NetworkAccessNotDisabledError(
                "The local model runtime must disable network access."
            )
        if not isinstance(runtime.model_version, str) or not runtime.model_version.strip():
            raise ValueError("The local model runtime must provide its model version.")
        self._runtime = runtime
        self._timeout_seconds = timeout_seconds

    def analyze_page(
        self,
        page: PreparedPage,
    ) -> tuple[CandidateObservation, ...]:
        """Analyze a prepared page; malformed output is rejected as a whole."""
        if not page.image_path.is_file():
            raise PreparedPageUnavailableError(
                f"Prepared page image is unavailable: {page.image_path}"
            )

        raw_observations = self._runtime.extract_observations(
            page.image_path,
            self._timeout_seconds,
        )
        if not isinstance(raw_observations, Sequence) or isinstance(
            raw_observations, (str, bytes, bytearray)
        ):
            raise ModelOutputValidationError(
                "The local model must return a sequence of observations."
            )

        candidates: list[CandidateObservation] = []
        for index, raw in enumerate(raw_observations):
            if not isinstance(raw, Mapping):
                raise ModelOutputValidationError(
                    f"Observation {index + 1} must be an object."
                )
            raw_candidate = dict(raw)
            reported_page = raw_candidate.get("source_page", page.source_page)
            if reported_page != page.source_page:
                raise ModelOutputValidationError(
                    f"Observation {index + 1} refers to source page "
                    f"{reported_page}, expected {page.source_page}."
                )
            runtime_version = self._runtime.model_version.strip()
            reported_version = raw_candidate.get("model_version", runtime_version)
            if reported_version != runtime_version:
                raise ModelOutputValidationError(
                    f"Observation {index + 1} model_version does not match the runtime."
                )
            raw_candidate["source_page"] = page.source_page
            raw_candidate["model_version"] = runtime_version
            try:
                candidate = validate_observation(raw_candidate)
            except ObservationValidationError as error:
                raise ModelOutputValidationError(
                    f"Observation {index + 1} is invalid: {error}"
                ) from error

            candidate = CandidateObservation(
                observation_type=candidate.observation_type,
                value=candidate.value,
                unit=candidate.unit,
                source_page=candidate.source_page,
                source_region=candidate.source_region,
                confidence=candidate.confidence,
                evidence_note=(
                    f"{candidate.evidence_note} "
                    "Model-reported confidence is uncalibrated; estimator confirmation is required."
                ),
                model_version=candidate.model_version,
            )
            candidates.append(candidate)

        return tuple(candidates)
