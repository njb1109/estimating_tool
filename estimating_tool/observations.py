"""Validated, unconfirmed observations returned by the local vision model."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from numbers import Real
from typing import Mapping


class ObservationType(str, Enum):
    DIMENSION = "dimension"
    SPACING = "spacing"
    PITCH = "pitch"
    OPENING = "opening"
    QUANTITY = "quantity"
    MATERIAL_CALLOUT = "material_callout"


class Unit(str, Enum):
    FEET = "ft"
    INCHES = "in"
    SQUARE_FEET = "ft²"
    CUBIC_FEET = "ft³"
    CUBIC_YARDS = "yd³"
    POUNDS = "lb"
    BOARD_FEET = "BF"
    LINEAR_FEET = "linear ft"
    PIECES = "pieces"
    SHEETS = "sheets"


@dataclass(frozen=True)
class SourceRegion:
    """A normalized rectangle within a prepared page image."""

    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class CandidateObservation:
    """An AI candidate; it is not an estimator-confirmed calculation input."""

    observation_type: ObservationType
    value: str | int | float
    unit: Unit | None
    source_page: int
    source_region: SourceRegion | None
    confidence: float
    evidence_note: str
    model_version: str


class ObservationValidationError(ValueError):
    """Raised when a model observation does not match the supported contract."""


_REQUIRED_FIELDS = {
    "observation_type",
    "value",
    "unit",
    "source_page",
    "confidence",
    "evidence_note",
    "model_version",
}
_OPTIONAL_FIELDS = {"source_region"}
_REGION_FIELDS = {"x0", "y0", "x1", "y1"}


def validate_observation(raw: Mapping[str, object]) -> CandidateObservation:
    """Parse and validate one model observation without confirming its value."""
    if not isinstance(raw, Mapping):
        raise ObservationValidationError("Observation must be an object.")

    keys = set(raw)
    missing = _REQUIRED_FIELDS - keys
    unexpected = keys - _REQUIRED_FIELDS - _OPTIONAL_FIELDS
    if missing:
        raise ObservationValidationError(
            f"Missing required fields: {', '.join(sorted(missing))}."
        )
    if unexpected:
        raise ObservationValidationError(
            f"Unsupported fields: {', '.join(sorted(unexpected))}."
        )

    try:
        observation_type = ObservationType(raw["observation_type"])
    except (TypeError, ValueError):
        raise ObservationValidationError("Unsupported observation_type.") from None

    value = raw["value"]
    if isinstance(value, bool) or not isinstance(value, (str, Real)):
        raise ObservationValidationError("value must be text or a finite number.")
    if isinstance(value, str):
        if not value.strip():
            raise ObservationValidationError("value must not be empty.")
        normalized_value: str | int | float = value
    else:
        numeric_value = float(value)
        if not math.isfinite(numeric_value):
            raise ObservationValidationError("value must be finite.")
        normalized_value = value if isinstance(value, int) else numeric_value

    unit_value = raw["unit"]
    if unit_value is None and observation_type is ObservationType.MATERIAL_CALLOUT:
        unit = None
    else:
        try:
            unit = Unit(unit_value)
        except (TypeError, ValueError):
            raise ObservationValidationError(
                "unit must be a supported US customary unit."
            ) from None

    source_page = raw["source_page"]
    if isinstance(source_page, bool) or not isinstance(source_page, int) or source_page < 1:
        raise ObservationValidationError("source_page must be a positive whole number.")

    confidence = raw["confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, Real):
        raise ObservationValidationError("confidence must be a number from 0 to 1.")
    confidence_value = float(confidence)
    if not math.isfinite(confidence_value) or not 0 <= confidence_value <= 1:
        raise ObservationValidationError("confidence must be a finite number from 0 to 1.")

    evidence_note = raw["evidence_note"]
    if not isinstance(evidence_note, str) or not evidence_note.strip():
        raise ObservationValidationError("evidence_note must not be empty.")

    model_version = raw["model_version"]
    if not isinstance(model_version, str) or not model_version.strip():
        raise ObservationValidationError("model_version must not be empty.")

    region_value = raw.get("source_region")
    region = _validate_region(region_value) if region_value is not None else None

    return CandidateObservation(
        observation_type=observation_type,
        value=normalized_value,
        unit=unit,
        source_page=source_page,
        source_region=region,
        confidence=confidence_value,
        evidence_note=evidence_note.strip(),
        model_version=model_version.strip(),
    )


def _validate_region(raw: object) -> SourceRegion:
    if not isinstance(raw, Mapping):
        raise ObservationValidationError("source_region must be an object.")
    if set(raw) != _REGION_FIELDS:
        raise ObservationValidationError(
            "source_region must contain exactly x0, y0, x1, and y1."
        )

    coordinates: dict[str, float] = {}
    for name in ("x0", "y0", "x1", "y1"):
        coordinate = raw[name]
        if isinstance(coordinate, bool) or not isinstance(coordinate, Real):
            raise ObservationValidationError(
                f"source_region.{name} must be a number from 0 to 1."
            )
        coordinate_value = float(coordinate)
        if not math.isfinite(coordinate_value) or not 0 <= coordinate_value <= 1:
            raise ObservationValidationError(
                f"source_region.{name} must be a finite number from 0 to 1."
            )
        coordinates[name] = coordinate_value

    if coordinates["x0"] >= coordinates["x1"] or coordinates["y0"] >= coordinates["y1"]:
        raise ObservationValidationError(
            "source_region must have positive width and height."
        )
    return SourceRegion(**coordinates)
