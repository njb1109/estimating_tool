import pytest

from estimating_tool.estimates import (
    NOMINAL_2X_FRAMING_SIZES,
    PRECUT_STUD_LENGTH_IN,
    ROOF_PITCH_OPTIONS,
    calculate_slab,
    calculate_wall_framing,
    calculate_wall_sheathing,
    calculate_roof_sheathing,
    calculate_selected_estimate,
    calculate_selected_estimates,
    missing_estimate_dimensions,
    normalize_dimension_value,
    suggest_dimension_key,
)


def test_concrete_slab_acceptance_case():
    result = calculate_slab(20, 30, 4, 0.03)
    assert result["base_quantity"] == "200 ft³"
    assert result["base_yards"] == "7.41 yd³"
    assert result["final_quantity"] == "206 ft³"
    assert result["final_yards"] == "7.63 yd³"


def test_wood_wall_acceptance_case():
    result = calculate_wall_framing(30, 16, 2, 4, waste=0.05)
    assert result["base_studs"] == 24
    assert result["base_plates"] == 90
    assert result["final_studs"] == 26
    assert result["final_plates"] == 94.5
    assert result["base_studs_board_feet"] == 123.5
    assert result["base_plates_board_feet"] == 60
    assert result["final_studs_board_feet"] == 129.675
    assert result["final_plates_board_feet"] == 63


@pytest.mark.parametrize(
    ("nominal_size", "width"),
    [
        ("2x4", 4),
        ("2x6", 6),
        ("2x8", 8),
        ("2x10", 10),
        ("2x12", 12),
        ("2x14", 14),
        ("2x16", 16),
    ],
)
def test_nominal_2x_board_foot_formulas(nominal_size, width):
    thickness, expected_width = NOMINAL_2X_FRAMING_SIZES[nominal_size]
    assert expected_width == width
    result = calculate_wall_framing(30, 16, thickness, width, waste=0.05)
    assert result["base_studs_board_feet"] == pytest.approx(
        24 * 2 * width * PRECUT_STUD_LENGTH_IN / 144
    )
    assert result["base_plates_board_feet"] == pytest.approx(90 * 2 * width / 12)


def test_wall_sheathing_acceptance_case():
    result = calculate_wall_sheathing(30, 40, 9, 32, 0.05)
    assert result["base_quantity"] == 40
    assert result["final_quantity"] == 42


def test_roof_sheathing_acceptance_case():
    result = calculate_roof_sheathing(30, 40, 2, 1.118, 32, 0.05)
    assert result["surface_area"] == 1672.528
    assert result["base_quantity"] == 53
    assert result["final_quantity"] == 56


@pytest.mark.parametrize(("rise", "degrees", "multiplier"), ROOF_PITCH_OPTIONS)
def test_roof_pitch_options_use_the_corresponding_multiplier(
    rise, degrees, multiplier
):
    estimate = calculate_selected_estimate(
        "Roof sheathing",
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "roof_overhang_ft": 2,
            "pitch_rise_in": rise,
        },
    )[0]

    assert f"pitch multiplier: {multiplier:.3f}" in estimate["assumptions"]


def test_selected_estimate_uses_requested_type_and_dimensions():
    slab = calculate_selected_estimate(
        "Concrete slab",
        {
            "footprint_length_ft": 20,
            "footprint_width_ft": 30,
            "slab_thickness_in": 4,
        },
    )
    framing = calculate_selected_estimate(
        "Wall framing",
        {
            "wall_length_ft": 30,
            "stud_spacing_in": 16,
            "framing_lumber_thickness_in": 2,
            "framing_lumber_width_in": 4,
        },
    )
    wall_sheathing = calculate_selected_estimate(
        "Wall sheathing",
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "wall_height_ft": 9,
        },
    )
    roof_sheathing = calculate_selected_estimate(
        "Roof sheathing",
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "roof_overhang_ft": 2,
            "pitch_rise_in": 6,
        },
    )

    assert slab[0]["final_quantity"] == "206 ft³ / 7.63 yd³"
    assert [item["item"] for item in framing] == ["Studs", "Plates"]
    assert framing[0]["base_quantity"] == "123.5"
    assert framing[0]["final_quantity"] == "129.68"
    assert framing[0]["unit"] == "board feet"
    assert framing[1]["base_quantity"] == "60"
    assert framing[1]["final_quantity"] == "63"
    assert framing[1]["unit"] == "board feet"
    assert wall_sheathing[0]["base_quantity"] == "40"
    assert wall_sheathing[0]["final_quantity"] == "42"
    assert "area = perimeter × 9 ft" in wall_sheathing[0]["assumptions"]
    assert "32 ft²/sheet" in wall_sheathing[0]["assumptions"]
    assert roof_sheathing[0]["base_quantity"] == "53"
    assert roof_sheathing[0]["final_quantity"] == "56"


def test_selected_estimate_rejects_missing_or_nonpositive_dimensions():
    with pytest.raises(ValueError, match="Footprint length"):
        calculate_selected_estimate(
            "Concrete slab",
            {
                "footprint_length_ft": 0,
                "footprint_width_ft": 30,
                "slab_thickness_in": 4,
            },
        )


def test_measurement_units_convert_to_the_calculation_unit():
    assert normalize_dimension_value("24", "in", "footprint_length_ft") == (
        2,
        "ft",
    )
    assert normalize_dimension_value("2", "ft", "slab_thickness_in") == (
        24,
        "in",
    )
    assert normalize_dimension_value("32", "sq ft", "sheet_area_ft2") == (
        32,
        "ft²",
    )
    assert normalize_dimension_value("1/2", "ft", "footprint_length_ft") == (
        0.5,
        "ft",
    )
    assert normalize_dimension_value(
        "1 1/2", "ft", "footprint_length_ft"
    ) == (1.5, "ft")
    assert normalize_dimension_value(
        "92-5/8", "in", "wall_height_ft"
    ) == (7.71875, "ft")
    assert normalize_dimension_value("1.25", "in", "slab_thickness_in") == (
        1.25,
        "in",
    )


def test_fraction_input_rejects_zero_denominator():
    with pytest.raises(ValueError, match="denominator"):
        normalize_dimension_value("1/0", "in", "slab_thickness_in")


def test_dimension_name_recognition_maps_exterior_wall_length_to_footprint_length():
    assert suggest_dimension_key("Overall exterior width") == "footprint_width_ft"
    assert suggest_dimension_key("Wall length") == "footprint_length_ft"
    assert (
        suggest_dimension_key("Exterior wall dimensions")
        == "footprint_length_ft"
    )
    assert suggest_dimension_key("Studs at 16 inches on center") == "stud_spacing_in"
    assert suggest_dimension_key("Wall height") == "wall_height_ft"


def test_wall_framing_uses_footprint_length_and_accepts_legacy_width():
    lumber = {
        "framing_lumber_thickness_in": 2,
        "framing_lumber_width_in": 4,
    }
    framing = calculate_selected_estimate(
        "Wall framing",
        {
            "footprint_length_ft": 20,
            "footprint_width_ft": 30,
            "stud_spacing_in": 16,
            **lumber,
        },
    )
    legacy_framing = calculate_selected_estimate(
        "Wall framing",
        {"footprint_width_ft": 30, "stud_spacing_in": 16, **lumber},
    )

    assert framing[0]["base_quantity"] == "82.33"
    assert legacy_framing[0]["base_quantity"] == "123.5"
    assert missing_estimate_dimensions(
        "Wall framing",
        {
            "footprint_width_ft": 30,
            "stud_spacing_in": 16,
            "framing_lumber_thickness_in": 2,
            "framing_lumber_width_in": 4,
        },
    ) == []
    assert missing_estimate_dimensions(
        "Wall framing",
        {"footprint_width_ft": 30, "stud_spacing_in": 16},
    ) == [
        "Nominal framing lumber thickness",
        "Nominal framing lumber width",
    ]


def test_wall_sheathing_does_not_require_wall_area_or_sheet_area_input():
    assert missing_estimate_dimensions(
        "Wall sheathing",
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "wall_height_ft": 9,
        },
    ) == []


def test_wall_sheathing_uses_derived_area_and_standard_sheet_coverage():
    result = calculate_selected_estimate(
        "Wall sheathing",
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "wall_height_ft": 9,
            "sheet_area_ft2": 64,
        },
    )[0]

    assert result["base_quantity"] == "40"
    assert result["final_quantity"] == "42"
    assert "calculated wall area: 1260 ft²" in result["assumptions"]
    assert "standard sheet area: 32 ft²/sheet" in result["assumptions"]


def test_roof_sheathing_does_not_require_area_or_sheet_coverage_input():
    dimensions = {
        "footprint_length_ft": 30,
        "footprint_width_ft": 40,
        "roof_overhang_ft": 2,
        "pitch_rise_in": 6,
    }

    assert missing_estimate_dimensions("Roof sheathing", dimensions) == []

    result = calculate_selected_estimate("Roof sheathing", dimensions)[0]
    assert result["base_quantity"] == "53"
    assert result["final_quantity"] == "56"
    assert "calculated roof area: 1672.53 ft²" in result["assumptions"]
    assert "standard sheet area: 32 ft²/sheet" in result["assumptions"]


def test_roof_sheathing_ignores_saved_sheet_area_measurement():
    result = calculate_selected_estimate(
        "Roof sheathing",
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "roof_overhang_ft": 2,
            "pitch_rise_in": 6,
            "sheet_area_ft2": 64,
        },
    )[0]

    assert result["base_quantity"] == "53"
    assert result["final_quantity"] == "56"


def test_multiple_estimate_types_reuse_confirmed_dimensions_and_sources():
    dimensions = {
        "footprint_length_ft": 20,
        "footprint_width_ft": 30,
        "slab_thickness_in": 4,
        "wall_length_ft": 30,
        "stud_spacing_in": 16,
        "framing_lumber_thickness_in": 2,
        "framing_lumber_width_in": 4,
    }
    items = calculate_selected_estimates(
        ["Concrete slab", "Wall framing"],
        dimensions,
        {
            "footprint_length_ft": "plan.pdf — page 1",
            "footprint_width_ft": "plan.pdf — page 1",
            "slab_thickness_in": "plan.pdf — page 2",
            "wall_length_ft": "plan.pdf — page 3",
            "stud_spacing_in": "plan.pdf — page 3",
            "framing_lumber_thickness_in": "Manual input",
            "framing_lumber_width_in": "Manual input",
        },
    )

    assert len(items) == 3
    assert items[0]["final_quantity"] == "206 ft³ / 7.63 yd³"
    assert items[0]["source_page"] == (
        "plan.pdf — page 1; plan.pdf — page 2"
    )
    assert items[1]["source_page"] == (
        "plan.pdf — page 1; plan.pdf — page 3; Manual input"
    )
    assert items[1]["base_quantity"] == "82.33"
    assert items[1]["final_quantity"] == "86.45"
