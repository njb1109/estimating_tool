import math


ESTIMATE_TYPES = (
    "Concrete slab",
    "Wall framing",
    "Wall sheathing",
    "Roof sheathing",
)


def format_quantity(value, unit):
    if unit in ("pieces", "sheets"):
        return f"{int(value)} {unit}"
    return f"{value:.2f}".rstrip("0").rstrip(".") + f" {unit}"


def _positive_measurement(measurements, key, label, allow_zero=False):
    try:
        value = float(measurements[key])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Enter a valid {label}.") from error
    if not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{label.capitalize()} must be greater than zero.")
    return value


def _estimate_item(group, item, base_quantity, waste_factor, final_quantity,
                   unit, assumptions):
    return {
        "group": group,
        "item": item,
        "base_quantity": str(base_quantity),
        "waste_factor": f"{waste_factor:.0%}",
        "final_quantity": str(final_quantity),
        "unit": unit,
        "source_page": "Manual input",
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


def calculate_wall_framing(wall_length_ft, spacing_in, waste=0.05):
    base_studs = math.ceil((wall_length_ft * 12 / spacing_in) + 1)
    plate_length = 3 * wall_length_ft
    return {
        "base_studs": base_studs,
        "base_plates": plate_length,
        "waste_factor": waste,
        "final_studs": math.ceil(base_studs * (1 + waste)),
        "final_plates": plate_length * (1 + waste),
        "formula": "ceil((wall length ft × 12 in/ft ÷ spacing in) + 1); plates = 3 × wall length ft",
    }


def calculate_wall_sheathing(length_ft, width_ft, wall_height_ft,
                             sheet_area_ft2=32, waste=0.05):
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


def calculate_roof_sheathing(length_ft, width_ft, overhang_ft,
                             pitch_multiplier, sheet_area_ft2=32,
                             waste=0.05):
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


def calculate_selected_estimate(estimate_type, measurements):
    if estimate_type == "Concrete slab":
        length = _positive_measurement(measurements, "length_ft", "slab length")
        width = _positive_measurement(measurements, "width_ft", "slab width")
        thickness = _positive_measurement(
            measurements, "thickness_in", "slab thickness"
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
            )
        ]

    if estimate_type == "Wall framing":
        length = _positive_measurement(
            measurements, "wall_length_ft", "wall length"
        )
        spacing = _positive_measurement(
            measurements, "spacing_in", "stud spacing"
        )
        result = calculate_wall_framing(length, spacing)
        assumptions = (
            f"Wall length: {length:g} ft; stud spacing: {spacing:g} in on center. "
            f"{result['formula']}"
        )
        return [
            _estimate_item(
                "Wood framing",
                "Studs",
                result["base_studs"],
                result["waste_factor"],
                result["final_studs"],
                "studs",
                assumptions,
            ),
            _estimate_item(
                "Wood framing",
                "Plates",
                f"{result['base_plates']:.2f}".rstrip("0").rstrip("."),
                result["waste_factor"],
                f"{result['final_plates']:.2f}".rstrip("0").rstrip("."),
                "linear ft",
                assumptions,
            ),
        ]

    if estimate_type == "Wall sheathing":
        length = _positive_measurement(
            measurements, "length_ft", "building length"
        )
        width = _positive_measurement(
            measurements, "width_ft", "building width"
        )
        wall_height = _positive_measurement(
            measurements, "wall_height_ft", "wall height"
        )
        sheet_area = _positive_measurement(
            measurements, "sheet_area_ft2", "sheet area"
        )
        result = calculate_wall_sheathing(
            length, width, wall_height, sheet_area
        )
        assumptions = (
            f"Building: {length:g} ft × {width:g} ft; wall height: "
            f"{wall_height:g} ft; sheet area: {sheet_area:g} ft². "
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
            )
        ]

    if estimate_type == "Roof sheathing":
        length = _positive_measurement(
            measurements, "length_ft", "building length"
        )
        width = _positive_measurement(
            measurements, "width_ft", "building width"
        )
        overhang = _positive_measurement(
            measurements, "overhang_ft", "roof overhang", allow_zero=True
        )
        pitch_rise = _positive_measurement(
            measurements, "pitch_rise_in", "roof pitch rise", allow_zero=True
        )
        sheet_area = _positive_measurement(
            measurements, "sheet_area_ft2", "sheet area"
        )
        pitch_multiplier = math.sqrt(1 + (pitch_rise / 12) ** 2)
        result = calculate_roof_sheathing(
            length, width, overhang, pitch_multiplier, sheet_area
        )
        assumptions = (
            f"Building: {length:g} ft × {width:g} ft; overhang: {overhang:g} ft "
            f"on each side; pitch: {pitch_rise:g}/12; sheet area: "
            f"{sheet_area:g} ft². {result['formula']}"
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
            )
        ]

    raise ValueError(f"Unsupported estimate type: {estimate_type}")
