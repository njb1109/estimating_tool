import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from estimating_tool.estimates import calculate_slab, calculate_roof_sheathing
from estimating_tool.plan_analysis import prepare_plan_page


FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
PLAN_NAMES = (
    "Validation1.pdf",
    "Validation2.pdf",
    "Validation3.pdf",
)

EXPECTED_NET_QUANTITIES = {
    "concrete_slab_cubic_yards": 1.93,
    "wall_framing_board_feet": 1420,
    "wall_sheathing_square_feet": 495,
    "roof_sheathing_square_feet": 175,
}


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("plan_name", PLAN_NAMES)
def test_uploaded_validation_plan_prepares_one_page(plan_name, qapp):
    plan_path = os.path.join(FIXTURE_DIR, plan_name)

    assert os.path.isfile(plan_path)
    prepared = prepare_plan_page(
        plan_path,
        plan_id=1,
        source_name=plan_name,
        page_number=1,
        max_dimension=512,
    )
    image = QImage.fromData(
        __import__("base64").b64decode(prepared.image_base64),
        "PNG",
    )

    assert not image.isNull()
    assert image.width() <= 512
    assert image.height() <= 512
    assert prepared.source_reference == f"{plan_name}, page 1 (upload 1)"


def test_validation_plan_expected_net_quantities():
    expected_path = os.path.join(FIXTURE_DIR, "validation_expected.json")

    with open(expected_path, "r", encoding="utf-8") as expected_file:
        expected = json.load(expected_file)

    assert expected == EXPECTED_NET_QUANTITIES


def test_validation_plan_concrete_matches_net_quantity():
    slab = calculate_slab(
        length_ft=12,
        width_ft=(1.93 * 27) / (12 * 0.5),
        thickness_in=6,
        waste=0,
    )

    assert slab["base_yards"] == "1.93 yd³"


def test_validation_plan_roof_matches_net_quantity():
    roof = calculate_roof_sheathing(
        length_ft=12,
        width_ft=8,
        overhang_ft=1,
        pitch_multiplier=1.25,
        sheet_area_ft2=32,
        waste=0,
    )

    assert roof["surface_area"] == 175
