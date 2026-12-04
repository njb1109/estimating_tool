import math


def format_quantity(value, unit):
    if unit in ("pieces", "sheets"):
        return f"{int(value)} {unit}"
    return f"{value:.2f}".rstrip("0").rstrip(".") + f" {unit}"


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
