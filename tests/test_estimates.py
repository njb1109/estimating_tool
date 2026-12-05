import pytest

from estimating_tool.estimates import (
    calculate_slab,
    calculate_wall_framing,
    calculate_wall_sheathing,
    calculate_roof_sheathing,
    calculate_selected_estimate,
)


def test_concrete_slab_acceptance_case():
    result = calculate_slab(20, 30, 4, 0.03)
    assert result["base_quantity"] == "200 ft³"
    assert result["base_yards"] == "7.41 yd³"
    assert result["final_quantity"] == "206 ft³"
    assert result["final_yards"] == "7.63 yd³"


def test_wood_wall_acceptance_case():
    result = calculate_wall_framing(30, 16, 0.05)
    assert result["base_studs"] == 24
    assert result["base_plates"] == 90
    assert result["final_studs"] == 26
    assert result["final_plates"] == 94.5


def test_wall_sheathing_acceptance_case():
    result = calculate_wall_sheathing(30, 40, 9, 32, 0.05)
    assert result["base_quantity"] == 40
    assert result["final_quantity"] == 42


def test_roof_sheathing_acceptance_case():
    result = calculate_roof_sheathing(30, 40, 2, 1.118, 32, 0.05)
    assert result["surface_area"] == 1672.528
    assert result["base_quantity"] == 53
    assert result["final_quantity"] == 56


def test_selected_estimate_uses_requested_type_and_dimensions():
    slab = calculate_selected_estimate(
        "Concrete slab",
        {"length_ft": 20, "width_ft": 30, "thickness_in": 4},
    )
    framing = calculate_selected_estimate(
        "Wall framing",
        {"wall_length_ft": 30, "spacing_in": 16},
    )
    wall_sheathing = calculate_selected_estimate(
        "Wall sheathing",
        {
            "length_ft": 30,
            "width_ft": 40,
            "wall_height_ft": 9,
            "sheet_area_ft2": 32,
        },
    )
    roof_sheathing = calculate_selected_estimate(
        "Roof sheathing",
        {
            "length_ft": 30,
            "width_ft": 40,
            "overhang_ft": 2,
            "pitch_rise_in": 6,
            "sheet_area_ft2": 32,
        },
    )

    assert slab[0]["final_quantity"] == "206 ft³ / 7.63 yd³"
    assert [item["item"] for item in framing] == ["Studs", "Plates"]
    assert framing[0]["base_quantity"] == "24"
    assert framing[0]["final_quantity"] == "26"
    assert wall_sheathing[0]["base_quantity"] == "40"
    assert wall_sheathing[0]["final_quantity"] == "42"
    assert roof_sheathing[0]["base_quantity"] == "53"
    assert roof_sheathing[0]["final_quantity"] == "56"


def test_selected_estimate_rejects_missing_or_nonpositive_dimensions():
    with pytest.raises(ValueError, match="Slab length"):
        calculate_selected_estimate(
            "Concrete slab",
            {"length_ft": 0, "width_ft": 30, "thickness_in": 4},
        )
