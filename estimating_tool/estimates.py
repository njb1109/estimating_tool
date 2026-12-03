"""Deterministic estimates from estimator-confirmed US customary measurements."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping, Sequence


@dataclass(frozen=True)
class EstimateLine:
    group: str
    item: str
    base_quantity: str
    waste_factor: str
    final_quantity: str
    unit: str
    source_page: str
    assumptions: str
    review_status: str


@dataclass(frozen=True)
class EstimateResult:
    lines: tuple[EstimateLine, ...]
    home_area: float | None
    can_finalize: bool

    def as_records(self) -> list[dict[str, object]]:
        return [asdict(line) for line in self.lines]


def build_estimate(measurements: Sequence[Mapping[str, object]]) -> EstimateResult:
    lines: list[EstimateLine] = []
    incomplete = False

    slab = _required_values(
        measurements,
        (("Slab length", "ft"), ("Slab width", "ft"), ("Slab thickness", "in")),
    )
    if slab is not None:
        values, sources, problem = slab
        if problem:
            lines.append(_incomplete("Concrete", "Slab", "3%", "ft³ / yd³", sources, problem))
            incomplete = True
        else:
            length, width, thickness = values
            base_ft3 = length * width * (thickness / 12)
            final_ft3 = base_ft3 * 1.03
            base_yd3 = base_ft3 / 27
            final_yd3 = final_ft3 / 27
            lines.append(
                EstimateLine(
                    "Concrete",
                    "Slab",
                    f"{_fmt(base_ft3)} ft³ / {_fmt(base_yd3)} yd³",
                    "3%",
                    f"{_fmt(final_ft3)} ft³ / {_fmt(final_yd3)} yd³",
                    "ft³ / yd³",
                    sources,
                    (
                        f"{_fmt(length)} ft × {_fmt(width)} ft × "
                        f"({_fmt(thickness)} in ÷ 12 in/ft); divide by 27 ft³/yd³; "
                        "apply 3% waste once."
                    ),
                    "Confirmed",
                )
            )

    framing = _required_values(
        measurements,
        (("Wall length", "ft"), ("Stud spacing", "in on center")),
    )
    if framing is not None:
        values, sources, problem = framing
        if problem:
            lines.append(
                _incomplete("Wood framing", "Wall framing", "5%", "pieces / linear ft", sources, problem)
            )
            incomplete = True
        else:
            wall_length, spacing = values
            base_studs = math.ceil(wall_length * 12 / spacing + 1)
            final_studs = math.ceil(base_studs * 1.05)
            base_plates = 3 * wall_length
            final_plates = base_plates * 1.05
            lines.extend(
                (
                    EstimateLine(
                        "Wood framing",
                        "Wall studs",
                        f"{base_studs} pieces",
                        "5%",
                        f"{final_studs} pieces",
                        "pieces",
                        sources,
                        (
                            f"ceil(({_fmt(wall_length)} ft × 12 in/ft ÷ "
                            f"{_fmt(spacing)} in) + 1); apply 5% waste, then ceil."
                        ),
                        "Confirmed",
                    ),
                    EstimateLine(
                        "Wood framing",
                        "Wall plates",
                        f"{_fmt(base_plates)} linear ft",
                        "5%",
                        f"{_fmt(final_plates)} linear ft",
                        "linear ft",
                        sources,
                        f"3 × {_fmt(wall_length)} ft; apply 5% waste once.",
                        "Confirmed",
                    ),
                )
            )

    footprint_values = (
        _required_values(
            measurements,
            (
                ("Footprint length", "ft"),
                ("Footprint width", "ft"),
                ("Wall height", "ft"),
                ("Sheet width", "ft"),
                ("Sheet length", "ft"),
            ),
        )
        if _has_measurement(measurements, "Wall height")
        else None
    )
    home_area: float | None = None
    footprint = _confirmed_values(
        measurements, (("Footprint length", "ft"), ("Footprint width", "ft"))
    )
    if footprint is not None:
        home_area = footprint[0] * footprint[1]

    if footprint_values is not None:
        values, sources, problem = footprint_values
        if problem:
            lines.append(_incomplete("Sheathing", "Wall sheets", "5%", "sheets", sources, problem))
            incomplete = True
        else:
            length, width, height, sheet_width, sheet_length = values
            area = 2 * (length + width) * height
            sheet_area = sheet_width * sheet_length
            base_sheets = math.ceil(area / sheet_area)
            final_sheets = math.ceil(base_sheets * 1.05)
            lines.append(
                EstimateLine(
                    "Sheathing",
                    "Wall sheets",
                    f"{base_sheets} sheets",
                    "5%",
                    f"{final_sheets} sheets",
                    "sheets",
                    sources,
                    (
                        f"2 × ({_fmt(length)} ft + {_fmt(width)} ft) × {_fmt(height)} ft "
                        f"÷ ({_fmt(sheet_width)} ft × {_fmt(sheet_length)} ft); "
                        "ceil base, apply 5% waste, then ceil."
                    ),
                    "Confirmed",
                )
            )

    roof_values = (
        _required_values(
            measurements,
            (
                ("Footprint length", "ft"),
                ("Footprint width", "ft"),
                ("Roof overhang", "ft"),
                ("Roof pitch", "pitch"),
                ("Sheet width", "ft"),
                ("Sheet length", "ft"),
            ),
        )
        if _has_measurement(measurements, "Roof overhang", "Roof pitch")
        else None
    )
    if roof_values is not None:
        values, sources, problem = roof_values
        pitch_multiplier: float | None = None
        if not problem:
            try:
                pitch_multiplier = _pitch_multiplier(_pitch_text(measurements))
            except ValueError as error:
                problem = str(error)
        if problem or pitch_multiplier is None:
            lines.append(
                _incomplete(
                    "Sheathing",
                    "Roof sheets",
                    "5%",
                    "sheets",
                    sources,
                    problem or "Confirm one roof pitch.",
                )
            )
            incomplete = True
        else:
            length, width, overhang, _, sheet_width, sheet_length = values
            plan_area = (length + 2 * overhang) * (width + 2 * overhang)
            roof_area = plan_area * pitch_multiplier
            sheet_area = sheet_width * sheet_length
            base_sheets = math.ceil(roof_area / sheet_area)
            final_sheets = math.ceil(base_sheets * 1.05)
            lines.append(
                EstimateLine(
                    "Sheathing",
                    "Roof sheets",
                    f"{base_sheets} sheets",
                    "5%",
                    f"{final_sheets} sheets",
                    "sheets",
                    sources,
                    (
                        f"({_fmt(length)} ft + 2 × {_fmt(overhang)} ft) × "
                        f"({_fmt(width)} ft + 2 × {_fmt(overhang)} ft) × "
                        f"{pitch_multiplier:.3f} ÷ "
                        f"({_fmt(sheet_width)} ft × {_fmt(sheet_length)} ft); "
                        "ceil base, apply 5% waste, then ceil."
                    ),
                    "Confirmed",
                )
            )

    unresolved = any(
        str(measurement.get("status", "")) not in {"Confirmed", "Excluded"}
        for measurement in measurements
    )
    can_finalize = bool(lines) and not incomplete and not unresolved
    return EstimateResult(tuple(lines), home_area, can_finalize)


def _required_values(
    measurements: Sequence[Mapping[str, object]],
    required: tuple[tuple[str, str], ...],
) -> tuple[list[float], str, str] | None:
    required_names = {_normalize_name(name) for name, _ in required}
    matching = [
        measurement
        for measurement in measurements
        if _normalize_name(measurement.get("name", "")) in required_names
        and measurement.get("status") != "Excluded"
    ]
    if not matching:
        return None

    values: list[float] = []
    missing: list[str] = []
    for name, expected_unit in required:
        matches = [
            measurement
            for measurement in matching
            if _normalize_name(measurement.get("name", "")) == _normalize_name(name)
        ]
        if len(matches) != 1:
            missing.append(f"{name} (missing or conflicting)")
            continue
        measurement = matches[0]
        if measurement.get("status") != "Confirmed":
            missing.append(f"{name} (needs confirmation)")
            continue
        if measurement.get("unit") != expected_unit:
            missing.append(f"{name} (enter {expected_unit})")
            continue
        try:
            value = float(str(measurement.get("value", "")).strip())
        except ValueError:
            if _normalize_name(name) == _normalize_name("Roof pitch"):
                values.append(1.0)
                continue
            missing.append(f"{name} (enter a number)")
            continue
        if not math.isfinite(value) or value <= 0:
            missing.append(f"{name} (must be greater than zero)")
            continue
        values.append(value)
    if missing:
        return values, _source_pages(matching), "Required input: " + ", ".join(missing)
    return values, _source_pages(matching), ""


def _confirmed_values(
    measurements: Sequence[Mapping[str, object]],
    required: tuple[tuple[str, str], ...],
) -> list[float] | None:
    values: list[float] = []
    for name, expected_unit in required:
        matches = [
            measurement
            for measurement in measurements
            if _normalize_name(measurement.get("name", "")) == _normalize_name(name)
            and measurement.get("status") == "Confirmed"
        ]
        if len(matches) != 1 or matches[0].get("unit") != expected_unit:
            return None
        try:
            value = float(str(matches[0].get("value", "")).strip())
        except ValueError:
            return None
        if not math.isfinite(value) or value <= 0:
            return None
        values.append(value)
    return values


def _has_measurement(
    measurements: Sequence[Mapping[str, object]], *names: str
) -> bool:
    normalized_names = {_normalize_name(name) for name in names}
    return any(
        _normalize_name(measurement.get("name", "")) in normalized_names
        and measurement.get("status") != "Excluded"
        for measurement in measurements
    )


def _normalize_name(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def _source_pages(measurements: Sequence[Mapping[str, object]]) -> str:
    pages = []
    for measurement in measurements:
        page = measurement.get("source_page")
        source = measurement.get("source_path")
        if page:
            source_name = Path(str(source)).name if source else ""
            label = f"Page {page}" + (f" ({source_name})" if source_name else "")
            if label not in pages:
                pages.append(label)
    return ", ".join(pages) or "Manual entry"


def _incomplete(
    group: str,
    item: str,
    waste: str,
    unit: str,
    source: str,
    reason: str,
) -> EstimateLine:
    return EstimateLine(
        group,
        item,
        "—",
        waste,
        "Needs estimator input",
        unit,
        source,
        reason,
        "Incomplete",
    )


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _pitch_text(measurements: Sequence[Mapping[str, object]]) -> str:
    matches = [
        measurement
        for measurement in measurements
        if _normalize_name(measurement.get("name", ""))
        == _normalize_name("Roof pitch")
        and measurement.get("status") == "Confirmed"
    ]
    if len(matches) != 1:
        raise ValueError("Confirm one roof pitch.")
    return str(matches[0].get("value", "")).strip()


def _pitch_multiplier(pitch: str) -> float:
    compact = pitch.replace(" ", "")
    multipliers = {"4/12": 1.054, "6/12": 1.118, "8/12": 1.202, "12/12": 1.414}
    try:
        return multipliers[compact]
    except KeyError as error:
        raise ValueError("Roof pitch must be 4/12, 6/12, 8/12, or 12/12.") from error
