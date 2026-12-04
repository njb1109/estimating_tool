from estimating_tool.estimates import (
    calculate_slab,
    calculate_wall_framing,
    calculate_wall_sheathing,
    calculate_roof_sheathing,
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
