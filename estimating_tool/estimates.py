import math
import re


ESTIMATE_TYPES = (
    "Concrete slab",
    "Wall framing",
    "Wall sheathing",
    "Roof sheathing",
)

DEFAULT_SHEATHING_SHEET_AREA_FT2: float = 32
_MIXED_FRACTION_PATTERN = re.compile(
    r"^(?:(\d+)(?:\s+|-))?(\d+)\s*/\s*(\d+)$"
)

DIMENSION_DEFINITIONS = {
    "footprint_length_ft": ("Footprint length", "ft"),
    "footprint_width_ft": ("Footprint width", "ft"),
    "slab_thickness_in": ("Slab thickness", "in"),
    "wall_length_ft": ("Wall length (legacy)", "ft"),
    "stud_spacing_in": ("Stud spacing", "in"),
    "framing_lumber_thickness_in": ("Nominal framing lumber thickness", "in"),
    "framing_lumber_width_in": ("Nominal framing lumber width", "in"),
    "wall_height_ft": ("Wall height", "ft"),
    "roof_overhang_ft": ("Roof overhang on each side", "ft"),
    "pitch_rise_in": ("Roof pitch rise per 12 in run", "in"),
    "sheet_area_ft2": ("Sheathing sheet area", "ft²"),
}

NOMINAL_2X_FRAMING_SIZES = {
    "2x4": (2, 4),
    "2x6": (2, 6),
    "2x8": (2, 8),
    "2x10": (2, 10),
    "2x12": (2, 12),
    "2x14": (2, 14),
    "2x16": (2, 16),
}

ROOF_PITCH_OPTIONS = (
    (0, 0.0, 1.000),
    (1, 4.8, 1.003),
    (2, 9.5, 1.014),
    (3, 14.0, 1.031),
    (4, 18.4, 1.054),
    (5, 22.6, 1.083),
    (6, 26.6, 1.118),
    (7, 30.3, 1.158),
    (8, 33.7, 1.202),
    (9, 36.9, 1.250),
    (10, 39.8, 1.302),
    (11, 42.5, 1.357),
    (12, 45.0, 1.414),
    (14, 49.4, 1.537),
    (16, 53.1, 1.667),
    (18, 56.3, 1.803),
)
ROOF_PITCH_MULTIPLIERS = {
    rise: multiplier
    for rise, _degrees, multiplier in ROOF_PITCH_OPTIONS
}
PRECUT_STUD_LENGTH_IN = 92.625

ESTIMATE_REQUIREMENTS = {
    "Concrete slab": (
        "footprint_length_ft", "footprint_width_ft", "slab_thickness_in",
    ),
    "Wall framing": (
        "footprint_length_ft", "stud_spacing_in",
        "framing_lumber_thickness_in", "framing_lumber_width_in",
    ),
    "Wall sheathing": (
        "footprint_length_ft", "footprint_width_ft", "wall_height_ft",
    ),
    "Roof sheathing": (
        "footprint_length_ft", "footprint_width_ft", "roof_overhang_ft",
        "pitch_rise_in",
    ),
}


def suggest_dimension_key(name):
    normalized = re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()
    words = set(normalized.split())
    if "lumber thickness" in normalized or "nominal thickness" in normalized:
        return "framing_lumber_thickness_in"
    if "lumber width" in normalized or "nominal width" in normalized:
        return "framing_lumber_width_in"
    if "stud spacing" in normalized or "on center" in normalized:
        return "stud_spacing_in"
    if any(term in normalized for term in (
        "slab thickness", "concrete thickness", "slab depth",
    )):
        return "slab_thickness_in"
    if "sheet area" in normalized or "panel area" in normalized:
        return "sheet_area_ft2"
    if "overhang" in normalized:
        return "roof_overhang_ft"
    if "roof pitch" in normalized or "pitch rise" in normalized:
        return "pitch_rise_in"
    if "wall height" in normalized or "exterior height" in normalized:
        return "wall_height_ft"
    if "wall" in words and (
        "length" in words
        or "run" in words
        or (
            words.intersection({"outside", "exterior"})
            and words.intersection({"dimension", "dimensions"})
        )
    ):
        return "footprint_length_ft"
    if (
        "width" in words
        and words.intersection({"outside", "exterior", "overall", "house", "building", "footprint"})
    ) or normalized == "width":
        return "footprint_width_ft"
    if (
        "length" in words
        and words.intersection({"outside", "exterior", "overall", "house", "building", "footprint"})
    ) or normalized == "length":
        return "footprint_length_ft"
    return ""


def canonicalize_dimensions(measurements):
    dimensions = dict(measurements)
    if "footprint_length_ft" not in dimensions and "wall_length_ft" in dimensions:
        dimensions["footprint_length_ft"] = dimensions["wall_length_ft"]
    return dimensions


def _dimensions_for_estimate(estimate_type, measurements):
    dimensions = canonicalize_dimensions(measurements)
    if (
        estimate_type == "Wall framing"
        and "footprint_length_ft" not in dimensions
        and "footprint_width_ft" in dimensions
    ):
        dimensions["footprint_length_ft"] = dimensions["footprint_width_ft"]
    return dimensions


def _canonical_sources(sources):
    references = dict(sources)
    if "footprint_length_ft" not in references and "wall_length_ft" in references:
        references["footprint_length_ft"] = references["wall_length_ft"]
    return references


def format_quantity(value, unit):
    if unit in ("pieces", "sheets"):
        return f"{int(value)} {unit}"
    return f"{value:.2f}".rstrip("0").rstrip(".") + f" {unit}"


def _positive_measurement(measurements, key, label, allow_zero=False):
    try:
        value = parse_measurement_number(measurements[key])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Enter a valid {label}.") from error
    if not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{label.capitalize()} must be greater than zero.")
    return value


def parse_measurement_number(value):
    if isinstance(value, str):
        text = value.strip()
        fraction_match = _MIXED_FRACTION_PATTERN.fullmatch(text)
        if fraction_match:
            whole_text, numerator_text, denominator_text = fraction_match.groups()
            denominator = int(denominator_text)
            if denominator == 0:
                raise ValueError("Fraction denominator must not be zero.")
            fraction = int(numerator_text) / denominator
            whole = int(whole_text) if whole_text is not None else 0
            return whole + fraction
        value = text
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise ValueError("Enter a numeric measurement value.") from error


def missing_estimate_dimensions(estimate_type, measurements):
    if estimate_type not in ESTIMATE_REQUIREMENTS:
        raise ValueError(f"Unsupported estimate type: {estimate_type}")
    measurements = _dimensions_for_estimate(estimate_type, measurements)
    return [
        DIMENSION_DEFINITIONS[key][0]
        for key in ESTIMATE_REQUIREMENTS[estimate_type]
        if key not in measurements
    ]


def normalize_dimension_value(value, unit, dimension_key):
    if dimension_key not in DIMENSION_DEFINITIONS:
        raise ValueError(f"Unsupported calculation dimension: {dimension_key}")
    numeric_value = parse_measurement_number(value)
    if not math.isfinite(numeric_value) or numeric_value < 0:
        raise ValueError("Measurement values must be finite and nonnegative.")

    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Enter a unit for the measurement.")
    expected_unit = DIMENSION_DEFINITIONS[dimension_key][1]
    normalized_unit = unit.strip().lower().replace(" ", "")
    if expected_unit == "ft²" and normalized_unit in {
        "ft²", "ft2", "sqft", "squarefeet",
    }:
        return numeric_value, expected_unit
    feet_units = {"ft", "foot", "feet", "'"}
    inches_units = {"in", "inch", "inches", '"'}
    if expected_unit == "ft":
        if normalized_unit in feet_units:
            return numeric_value, expected_unit
        if normalized_unit in inches_units:
            return numeric_value / 12, expected_unit
    elif expected_unit == "in":
        if normalized_unit in inches_units:
            return numeric_value, expected_unit
        if normalized_unit in feet_units:
            return numeric_value * 12, expected_unit
    raise ValueError(
        f"Unit '{unit}' is not compatible with {DIMENSION_DEFINITIONS[dimension_key][0]}."
    )


def _estimate_source(estimate_type, sources):
    sources = dict(sources)
    if (
        estimate_type == "Wall framing"
        and "footprint_length_ft" not in sources
        and "footprint_width_ft" in sources
    ):
        sources["footprint_length_ft"] = sources["footprint_width_ft"]
    references = dict.fromkeys(
        sources.get(key, "Confirmed measurement")
        for key in ESTIMATE_REQUIREMENTS[estimate_type]
    )
    return "; ".join(references)


def _estimate_item(group, item, base_quantity, waste_factor, final_quantity,
                   unit, assumptions, source_page):
    return {
        "group": group,
        "item": item,
        "base_quantity": str(base_quantity),
        "waste_factor": f"{waste_factor:.0%}",
        "final_quantity": str(final_quantity),
        "unit": unit,
        "source_page": source_page,
        "assumptions": assumptions,
        "review_status": "Draft",
    }


def calculate_slab(length_ft, width_ft, thickness_in, waste=0.03):
    volume_ft3 = length_ft * width_ft * (thickness_in / 12)
    base_yards = volume_ft3 / 27
    final_ft3 = volume_ft3 * (1 + waste)
    final_yards = base_yards * (1 + waste)
    return {
        "base_quantity": format_quantity(volume_ft3, "ft³"),
        "base_yards": format_quantity(base_yards, "yd³"),
        "waste_factor": waste,
        "final_quantity": format_quantity(final_ft3, "ft³"),
        "final_yards": format_quantity(final_yards, "yd³"),
        "formula": (
            f"({length_ft:g} ft × {width_ft:g} ft × "
            f"({thickness_in:g} in ÷ 12 in/ft))"
        ),
    }


def calculate_wall_framing(
    wall_length_ft,
    spacing_in,
    lumber_thickness_in,
    lumber_width_in,
    stud_length_in=PRECUT_STUD_LENGTH_IN,
    waste=0.05,
):
    nominal_size = (lumber_thickness_in, lumber_width_in)
    if nominal_size not in NOMINAL_2X_FRAMING_SIZES.values():
        raise ValueError(
            "Select a supported nominal size: 2x4, 2x6, 2x8, 2x10, "
            "2x12, 2x14, or 2x16."
        )
    if lumber_thickness_in <= 0 or lumber_width_in <= 0:
        raise ValueError("Nominal lumber thickness and width must be greater than zero.")
    if stud_length_in <= 0:
        raise ValueError("Stud length must be greater than zero.")
    base_studs = math.ceil((wall_length_ft * 12 / spacing_in) + 1)
    plate_length = 3 * wall_length_ft
    base_studs_board_feet = (
        base_studs * lumber_thickness_in * lumber_width_in * stud_length_in / 144
    )
    base_plates_board_feet = (
        plate_length * lumber_thickness_in * lumber_width_in / 12
    )
    return {
        "base_studs": base_studs,
        "base_plates": plate_length,
        "base_studs_board_feet": base_studs_board_feet,
        "base_plates_board_feet": base_plates_board_feet,
        "waste_factor": waste,
        "final_studs": math.ceil(base_studs * (1 + waste)),
        "final_plates": plate_length * (1 + waste),
        "final_studs_board_feet": base_studs_board_feet * (1 + waste),
        "final_plates_board_feet": base_plates_board_feet * (1 + waste),
        "formula": (
            "ceil((wall length ft × 12 in/ft ÷ spacing in) + 1); "
            "plates = 3 × wall length ft; "
            f"stud board feet = (nominal thickness in × nominal width in × "
            f"{stud_length_in:g} in stud length) ÷ 144; plate board feet = "
            "(nominal thickness in × nominal width in × plate length ft) ÷ 12"
        ),
    }


def calculate_wall_sheathing(
    length_ft,
    width_ft,
    wall_height_ft,
    sheet_area_ft2: float = DEFAULT_SHEATHING_SHEET_AREA_FT2,
    waste=0.05,
):
    perimeter = 2 * (length_ft + width_ft)
    area = perimeter * wall_height_ft
    base_sheets = math.ceil(area / sheet_area_ft2)
    return {
        "base_quantity": base_sheets,
        "waste_factor": waste,
        "final_quantity": math.ceil(base_sheets * (1 + waste)),
        "formula": (
            f"perimeter = 2 × ({length_ft:g} ft + {width_ft:g} ft); "
            f"area = perimeter × {wall_height_ft:g} ft; "
            f"base = ceil(area ÷ {sheet_area_ft2:g} ft²/sheet); "
            "final = ceil(base × 1.05)"
        ),
    }


def calculate_roof_sheathing(
    length_ft,
    width_ft,
    overhang_ft,
    pitch_multiplier,
    sheet_area_ft2: float = DEFAULT_SHEATHING_SHEET_AREA_FT2,
    waste=0.05,
):
    plan_area = (length_ft + 2 * overhang_ft) * (width_ft + 2 * overhang_ft)
    surface_area = round(plan_area * pitch_multiplier, 3)
    base_sheets = math.ceil(surface_area / sheet_area_ft2)
    return {
        "base_quantity": base_sheets,
        "waste_factor": waste,
        "final_quantity": math.ceil(base_sheets * (1 + waste)),
        "surface_area": surface_area,
        "formula": (
            f"plan area = ({length_ft:g} ft + {2 * overhang_ft:g} ft) × "
            f"({width_ft:g} ft + {2 * overhang_ft:g} ft); "
            f"surface = plan area × {pitch_multiplier:g}; "
            f"base = ceil(surface ÷ {sheet_area_ft2:g} ft²/sheet); "
            "final = ceil(base × (1 + waste))"
        ),
    }


def calculate_selected_estimate(
    estimate_type, measurements, sources=None, include_unrounded=False
):
    if estimate_type not in ESTIMATE_REQUIREMENTS:
        raise ValueError(f"Unsupported estimate type: {estimate_type}")
    measurements = _dimensions_for_estimate(estimate_type, measurements)
    sources = _canonical_sources(sources or {})
    source_page = _estimate_source(estimate_type, sources)
    if estimate_type == "Concrete slab":
        length = _positive_measurement(
            measurements, "footprint_length_ft", "footprint length"
        )
        width = _positive_measurement(
            measurements, "footprint_width_ft", "footprint width"
        )
        thickness = _positive_measurement(
            measurements, "slab_thickness_in", "slab thickness"
        )
        result = calculate_slab(length, width, thickness)
        return [
            _estimate_item(
                "Concrete",
                "Slab",
                f"{result['base_quantity']} / {result['base_yards']}",
                result["waste_factor"],
                f"{result['final_quantity']} / {result['final_yards']}",
                "ft³, yd³",
                result["formula"],
                source_page,
            )
        ]

    if estimate_type == "Wall framing":
        length = _positive_measurement(
            measurements, "footprint_length_ft", "footprint length"
        )
        spacing = _positive_measurement(
            measurements, "stud_spacing_in", "stud spacing"
        )
        lumber_thickness = _positive_measurement(
            measurements,
            "framing_lumber_thickness_in",
            "nominal framing lumber thickness",
        )
        lumber_width = _positive_measurement(
            measurements,
            "framing_lumber_width_in",
            "nominal framing lumber width",
        )
        result = calculate_wall_framing(
            length,
            spacing,
            lumber_thickness,
            lumber_width,
        )
        assumptions = (
            f"Wall length: {length:g} ft; stud spacing: {spacing:g} in on center. "
            f"Nominal lumber size: {lumber_thickness:g} × {lumber_width:g} in; "
            f"stud length: {PRECUT_STUD_LENGTH_IN:g} in precut "
            f"({PRECUT_STUD_LENGTH_IN / 12:g} ft). "
            f"{result['formula']}"
        )
        items = [
            _estimate_item(
                "Wood framing",
                "Studs",
                f"{result['base_studs_board_feet']:.2f}".rstrip("0").rstrip("."),
                result["waste_factor"],
                f"{result['final_studs_board_feet']:.2f}".rstrip("0").rstrip("."),
                "board feet",
                assumptions,
                source_page,
            ),
            _estimate_item(
                "Wood framing",
                "Plates",
                f"{result['base_plates_board_feet']:.2f}".rstrip("0").rstrip("."),
                result["waste_factor"],
                f"{result['final_plates_board_feet']:.2f}".rstrip("0").rstrip("."),
                "board feet",
                assumptions,
                source_page,
            ),
        ]
        if include_unrounded:
            items[0]["_base_quantity_raw"] = result["base_studs_board_feet"]
            items[0]["_final_quantity_raw"] = result["final_studs_board_feet"]
            items[1]["_base_quantity_raw"] = result["base_plates_board_feet"]
            items[1]["_final_quantity_raw"] = result["final_plates_board_feet"]
        return items

    if estimate_type == "Wall sheathing":
        length = _positive_measurement(
            measurements, "footprint_length_ft", "footprint length"
        )
        width = _positive_measurement(
            measurements, "footprint_width_ft", "footprint width"
        )
        wall_height = _positive_measurement(
            measurements, "wall_height_ft", "wall height"
        )
        perimeter = 2 * (length + width)
        wall_area = perimeter * wall_height
        result = calculate_wall_sheathing(length, width, wall_height)
        assumptions = (
            f"Building: {length:g} ft × {width:g} ft; total exterior wall "
            f"length: {perimeter:g} ft; wall height: {wall_height:g} ft; "
            f"calculated wall area: {wall_area:g} ft²; standard sheet area: "
            f"{DEFAULT_SHEATHING_SHEET_AREA_FT2} ft²/sheet. "
            f"{result['formula']}"
        )
        return [
            _estimate_item(
                "Sheathing/board",
                "Wall sheathing",
                result["base_quantity"],
                result["waste_factor"],
                result["final_quantity"],
                "sheets",
                assumptions,
                source_page,
            )
        ]

    if estimate_type == "Roof sheathing":
        length = _positive_measurement(
            measurements, "footprint_length_ft", "footprint length"
        )
        width = _positive_measurement(
            measurements, "footprint_width_ft", "footprint width"
        )
        overhang = _positive_measurement(
            measurements, "roof_overhang_ft", "roof overhang", allow_zero=True
        )
        pitch_rise = _positive_measurement(
            measurements, "pitch_rise_in", "roof pitch rise", allow_zero=True
        )
        pitch_multiplier = ROOF_PITCH_MULTIPLIERS.get(
            pitch_rise,
            round(math.sqrt(1 + (pitch_rise / 12) ** 2), 3),
        )
        result = calculate_roof_sheathing(
            length, width, overhang, pitch_multiplier
        )
        assumptions = (
            f"Building: {length:g} ft × {width:g} ft; overhang: {overhang:g} ft "
            f"on each side; pitch: {pitch_rise:g}/12; "
            f"pitch multiplier: {pitch_multiplier:.3f}; calculated roof area: "
            f"{result['surface_area']:g} ft²; standard sheet area: "
            f"{DEFAULT_SHEATHING_SHEET_AREA_FT2} ft²/sheet. "
            f"{result['formula']}"
        )
        return [
            _estimate_item(
                "Sheathing/board",
                "Roof sheathing",
                result["base_quantity"],
                result["waste_factor"],
                result["final_quantity"],
                "sheets",
                assumptions,
                source_page,
            )
        ]

    raise ValueError(f"Unsupported estimate type: {estimate_type}")


def calculate_selected_estimates(
    estimate_types, measurements, sources=None, include_unrounded=False
):
    if not estimate_types:
        raise ValueError("Select at least one estimate type.")
    items = []
    for estimate_type in estimate_types:
        items.extend(
            calculate_selected_estimate(
                estimate_type,
                measurements,
                sources,
                include_unrounded=include_unrounded,
            )
        )
    return items
