import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPdfWriter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QDialog, QHeaderView, QLabel, QLineEdit,
    QFileDialog, QListWidget, QMessageBox, QPushButton, QScrollArea,
    QTableWidget, QTableWidgetItem,
)

from estimating_tool import interactive_app
from estimating_tool.interactive_app import EstimatingApp
from estimating_tool.plan_metadata import format_file_size
from estimating_tool.project_store import ProjectStore


def _write_pdf(path):
    writer = QPdfWriter(str(path))
    painter = QPainter(writer)
    painter.drawText(100, 100, "First page")
    writer.newPage()
    painter.drawText(100, 100, "Second page")
    painter.end()
    del painter
    del writer


def _write_png(path):
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    assert image.save(str(path))


def _accept_with_all_pages_selected(dialog):
    select_all_button = dialog.findChild(
        QPushButton, "selectAllPagesButton"
    )
    assert select_all_button is not None
    select_all_button.click()
    return QDialog.DialogCode.Accepted


def _select_all_pages_and_approve(dialog):
    if dialog.windowTitle() == "Select plan pages":
        select_all_button = dialog.findChild(
            QPushButton, "selectAllPagesButton"
        )
        assert select_all_button is not None
        select_all_button.click()
    else:
        assert dialog.windowTitle() == "Send plan pages to GitHub Copilot?"
        assert dialog.findChild(
            QScrollArea, "copilotConsentPageScrollArea"
        ) is not None
    return QDialog.DialogCode.Accepted


def _edit_and_delete_selected_notes(dialog):
    notes_list = dialog.findChild(QListWidget, "planNotesList")
    assert notes_list is not None
    notes_list.setCurrentRow(0)
    edit_button = dialog.findChild(QPushButton, "editSelectedNoteButton")
    assert edit_button is not None
    edit_button.click()
    editor = notes_list.findChild(QLineEdit)
    assert editor is not None
    editor.setText("Edited note")
    QTest.keyClick(editor, Qt.Key.Key_Enter)
    notes_list.setCurrentRow(1)
    delete_button = dialog.findChild(QPushButton, "deleteSelectedNotesButton")
    assert delete_button is not None
    delete_button.click()
    return QDialog.DialogCode.Accepted


def test_unavailable_previous_copilot_default_migrates_to_auto():
    class Settings:
        def __init__(self):
            self.values = {"copilot_model": "gpt-5.4"}

        def value(self, key, default=None):
            return self.values.get(key, default)

        def setValue(self, key, value):
            self.values[key] = value

    settings = Settings()

    assert interactive_app._configured_copilot_model(settings) == "auto"
    assert settings.values["copilot_model"] == "auto"


def test_estimate_input_dialog_prompts_for_dimensions_missing_from_the_plan():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.EstimateInputDialog({
        "footprint_length_ft": 30,
        "footprint_width_ft": 40,
        "slab_thickness_in": 4,
        "stud_spacing_in": 16,
    })

    assert list(dialog.checkboxes) == [
        "Concrete slab",
        "Wall framing",
        "Wall sheathing",
        "Roof sheathing",
    ]
    assert dialog.checkboxes["Concrete slab"].isEnabled()
    assert dialog.checkboxes["Wall framing"].isEnabled()
    assert dialog.checkboxes["Wall sheathing"].isEnabled()
    assert dialog.checkboxes["Roof sheathing"].isEnabled()
    dialog.checkboxes["Concrete slab"].setChecked(True)
    dialog.checkboxes["Wall sheathing"].setChecked(True)
    assert dialog.selected_types() == ["Concrete slab", "Wall sheathing"]
    assert set(dialog.missing_fields) == {"wall_height_ft"}
    dialog.missing_fields["wall_height_ft"].setText("9 1/2")
    assert dialog.manual_dimensions() == {"wall_height_ft": 9.5}
    assert "sheet_area_ft2" not in dialog.missing_fields
    dialog.checkboxes["Roof sheathing"].setChecked(True)
    assert "sheet_area_ft2" not in dialog.missing_fields
    assert {"roof_overhang_ft", "pitch_rise_in"}.issubset(dialog.missing_fields)
    dialog.close()


def test_measurement_dialog_maps_and_converts_a_dimension():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.MeasurementReviewDialog()
    dialog.dimension_combo.setCurrentIndex(
        dialog.dimension_combo.findData("footprint_length_ft")
    )
    dialog.name_edit.setText("Plan footprint dimension")
    dialog.value_edit.setText("24")
    dialog.unit_edit.setText("in")
    assert dialog.source_edit.text() == ""
    with pytest.raises(ValueError, match="source page are required"):
        dialog.measurement()
    dialog.source_edit.setText("plan.pdf — page 1")

    assert dialog.measurement() == {
        "dimension_key": "footprint_length_ft",
        "name": "Plan footprint dimension",
        "value": 2,
        "unit": "ft",
        "source_page": "plan.pdf — page 1",
        "evidence": "",
    }
    assert not dialog.evidence_is_required
    dialog.close()


def test_measurement_dialog_accepts_mixed_fraction():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.MeasurementReviewDialog()
    dialog.dimension_combo.setCurrentIndex(
        dialog.dimension_combo.findData("footprint_length_ft")
    )
    dialog.value_edit.setText("1-1/2")
    dialog.unit_edit.setText("ft")
    dialog.source_edit.setText("plan.pdf — page 1")

    assert dialog.measurement()["value"] == 1.5
    dialog.close()


def test_measurement_preset_updates_autofilled_name_and_unit():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.MeasurementReviewDialog()
    first_preset = "footprint_length_ft"
    second_preset = "slab_thickness_in"

    dialog.dimension_combo.setCurrentIndex(
        dialog.dimension_combo.findData(first_preset)
    )
    first_name, first_unit = interactive_app.DIMENSION_DEFINITIONS[first_preset]
    assert dialog.name_edit.text() == first_name
    assert dialog.unit_edit.text() == first_unit

    dialog.dimension_combo.setCurrentIndex(
        dialog.dimension_combo.findData(second_preset)
    )
    second_name, second_unit = interactive_app.DIMENSION_DEFINITIONS[second_preset]
    assert dialog.name_edit.text() == second_name
    assert dialog.unit_edit.text() == second_unit
    dialog.close()


def test_export_pdf_creates_readable_report_at_selected_path(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    store = ProjectStore(database_path=tmp_path / "projects.sqlite3")
    project_id = store.create_project("Export project")
    items = [{
        "group": "Concrete",
        "item": "Slab",
        "base_quantity": "200 ft³ / 7.41 yd³",
        "waste_factor": "3%",
        "final_quantity": "206 ft³ / 7.63 yd³",
        "unit": "ft³, yd³",
        "source_page": "plan.pdf — page 1",
        "assumptions": "20 ft × 30 ft × 4 in",
        "review_status": "Finalized",
    }]
    store.save_estimate(project_id, items, status="finalized")
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    target_path = tmp_path / "estimate"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(target_path), "PDF (*.pdf)"),
    )
    messages = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *_args: messages.append(_args[2]),
    )

    window.export_estimate("pdf")

    pdf_path = tmp_path / "estimate.pdf"
    assert pdf_path.is_file()
    with pdf_path.open("rb") as exported_pdf:
        assert exported_pdf.read(5) == b"%PDF-"
    document = QPdfDocument()
    assert document.load(str(pdf_path)) == QPdfDocument.Error.None_
    assert document.pageCount() == 1
    page_image = document.render(0, QSize(792, 612))
    assert not page_image.isNull()
    assert any(
        page_image.pixelColor(x, y).lightness() < 245
        for x in range(0, page_image.width(), 8)
        for y in range(0, page_image.height(), 8)
    )
    assert str(pdf_path) in messages[0]
    document.close()
    window.close()
    store.close()


def test_candidate_measurement_requires_explicit_source_verification():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.MeasurementReviewDialog(
        {
            "name": "Wall length",
            "value": "30",
            "unit": "ft",
            "source_page": "plan.pdf — page 1",
            "evidence": "Dimension line.",
            "dimension_key": "",
        },
        requires_verification=True,
    )
    assert dialog.dimension_combo.currentData() == "footprint_length_ft"
    assert dialog.evidence_is_required

    with pytest.raises(ValueError, match="confirm the candidate"):
        dialog.measurement()

    dialog.verification.setChecked(True)
    assert dialog.measurement()["value"] == 30
    dialog.close()


def test_manual_measurement_with_source_reference_does_not_require_evidence():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.MeasurementReviewDialog({
        "name": "Wall length",
        "value": "30",
        "unit": "ft",
        "source_page": "plan.pdf — page 1",
        "evidence": "",
        "dimension_key": "footprint_length_ft",
    })

    assert not dialog.evidence_is_required
    assert dialog.measurement()["evidence"] == ""
    dialog.close()


def test_review_table_keeps_full_cell_text_available_by_horizontal_scrolling():
    app = QApplication.instance() or QApplication([])
    window = EstimatingApp()
    window.resize(900, 600)
    window.review_table.insertRow(0)
    values = [
        "Long measurement entry " * 10,
        "30",
        "ft",
        "long-plan-filename.pdf, page 1 (upload 100)",
        "",
        "Confirmed",
    ]
    for column, value in enumerate(values):
        window.review_table.setItem(0, column, QTableWidgetItem(value))
    window.resize_review_table()
    window.show()
    app.processEvents()

    assert window.review_table.textElideMode() == Qt.TextElideMode.ElideNone
    assert (
        window.review_table.horizontalScrollMode()
        == QAbstractItemView.ScrollMode.ScrollPerPixel
    )
    assert window.review_table.horizontalScrollBar().maximum() > 0
    window.close()


def test_copilot_consent_page_list_can_be_scrolled():
    app = QApplication.instance() or QApplication([])
    source_references = [
        f"Long residential drawing set filename, page {page_number}"
        for page_number in range(1, 41)
    ]
    dialog = interactive_app.CopilotConsentDialog(source_references, "auto")
    scroll_area = dialog.findChild(
        QScrollArea, "copilotConsentPageScrollArea"
    )
    page_list = dialog.findChild(QLabel, "copilotConsentPageList")
    assert scroll_area is not None
    assert page_list is not None
    assert scroll_area.verticalScrollBarPolicy() == (
        Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    dialog.show()
    app.processEvents()

    scroll_bar = scroll_area.verticalScrollBar()
    assert scroll_bar.maximum() > 0
    scroll_bar.setValue(scroll_bar.maximum())
    assert scroll_bar.value() == scroll_bar.maximum()
    assert source_references[0] in page_list.text()
    assert source_references[-1] in page_list.text()
    dialog.close()


def test_wall_framing_dialog_reuses_confirmed_footprint_length():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.EstimateInputDialog(
        {
            "footprint_length_ft": 30,
            "stud_spacing_in": 16,
            "framing_lumber_thickness_in": 2,
            "framing_lumber_width_in": 4,
        }
    )

    assert "Wall framing — ready" in dialog.checkboxes["Wall framing"].text()
    dialog.checkboxes["Wall framing"].setChecked(True)
    assert dialog.missing_fields == {}
    dialog.close()


def test_wall_framing_dialog_requires_confirmed_lumber_dimensions():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.EstimateInputDialog(
        {"footprint_length_ft": 30, "stud_spacing_in": 16}
    )

    dialog.checkboxes["Wall framing"].setChecked(True)
    assert set(dialog.missing_fields) == {
        "framing_lumber_thickness_in",
        "framing_lumber_width_in",
    }
    assert dialog.manual_dimensions() == {
        "framing_lumber_thickness_in": 2.0,
        "framing_lumber_width_in": 4.0,
    }
    width_field = dialog.missing_fields["framing_lumber_width_in"]
    assert width_field.findText("14 in") >= 0
    assert width_field.findText("16 in") >= 0
    dialog.close()


def test_roof_pitch_selector_offers_all_options_and_requires_selection():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.EstimateInputDialog(
        {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "roof_overhang_ft": 2,
        }
    )
    dialog.checkboxes["Roof sheathing"].setChecked(True)
    pitch_field = dialog.missing_fields["pitch_rise_in"]
    assert pitch_field.count() == 17
    assert pitch_field.itemText(0) == "Select roof pitch"
    with pytest.raises(ValueError, match="Select roof pitch"):
        dialog.manual_dimensions()

    pitch_field.setCurrentIndex(pitch_field.findData(18))
    assert dialog.manual_dimensions()["pitch_rise_in"] == 18
    assert "18/12 (56.3°) — 1.803" in [
        pitch_field.itemText(index) for index in range(pitch_field.count())
    ]
    dialog.close()


def test_multifloor_estimate_shows_per_floor_and_summed_wall_quantities(
    tmp_path, monkeypatch
):
    app = QApplication.instance() or QApplication([])
    store = ProjectStore(database_path=tmp_path / "multifloor-estimate.sqlite3")
    window = EstimatingApp(project_store=store)
    measurements = []
    for floor, wall_height in (("First floor", 9), ("Second floor", 8)):
        values = {
            "footprint_length_ft": 30,
            "footprint_width_ft": 40,
            "wall_height_ft": wall_height,
            "stud_spacing_in": 16,
            "framing_lumber_thickness_in": 2,
            "framing_lumber_width_in": 4,
        }
        measurements.extend(
            {
                "dimension_key": key,
                "value": value,
                "floor_label": floor,
                "source_page": f"{floor} plan",
            }
            for key, value in values.items()
        )
    measurements.extend(
        {
            "dimension_key": key,
            "value": value,
            "floor_label": "Roof / building-wide",
            "source_page": "Roof plan",
        }
        for key, value in {
            "roof_overhang_ft": 2,
            "pitch_rise_in": 6,
        }.items()
    )

    class SelectedFloorEstimates:
        def __init__(
            self, _measurements, _parent, available_types=None,
            preselected_types=(), **_kwargs,
        ):
            self.available_types = available_types
            self.preselected_types = preselected_types

        def exec(self):
            return QDialog.DialogCode.Accepted

        def selected_types(self):
            if self.preselected_types:
                return list(self.preselected_types)
            return ["Wall framing", "Wall sheathing", "Roof sheathing"]

        def manual_dimensions(self):
            return {}

    monkeypatch.setattr(
        interactive_app, "EstimateInputDialog", SelectedFloorEstimates
    )
    items, manual_records = window._calculate_multi_floor_items(
        measurements, ["First floor", "Second floor"]
    )

    assert manual_records == []
    assert len(items) == 10
    totals = {item["item"]: item for item in items if item["item"].startswith("Total")}
    assert totals["Total — Studs"]["base_quantity"] == "247"
    assert totals["Total — Studs"]["final_quantity"] == "259.35"
    assert totals["Total — Wall sheathing"]["base_quantity"] == "75"
    assert totals["Total — Wall sheathing"]["final_quantity"] == "79"
    roof_rows = [item for item in items if item["item"] == "Roof sheathing"]
    assert len(roof_rows) == 1
    assert roof_rows[0]["base_quantity"] == "53"
    assert roof_rows[0]["final_quantity"] == "56"
    assert any(item["item"] == "First floor — Studs" for item in items)
    assert any(item["item"] == "Second floor — Wall sheathing" for item in items)
    window.close()
    store.close()


def test_floor_assignment_dialog_requires_confirming_ai_suggestions():
    app = QApplication.instance() or QApplication([])
    dialog = interactive_app.FloorAssignmentDialog([
        {
            "source_plan_id": 1,
            "page_number": 1,
            "source_page": "plan.pdf, page 1",
            "suggested_floor": "First floor",
            "evidence": "First floor title",
            "uncertainty_status": "not_uncertain",
            "confirmed_floor": "",
        },
        {
            "source_plan_id": 1,
            "page_number": 2,
            "source_page": "plan.pdf, page 2",
            "suggested_floor": "",
            "evidence": "",
            "uncertainty_status": "uncertain",
            "confirmed_floor": "",
        },
    ])

    assert dialog.assignments()[0]["confirmed_floor"] == "First floor"
    assert dialog.assignments()[1]["confirmed_floor"] == ""
    dialog.floor_fields[1].setCurrentText("Second floor")
    assert dialog.assignments()[1]["confirmed_floor"] == "Second floor"
    dialog.close()


def test_calculation_requires_floor_confirmation_for_every_uploaded_page(
    tmp_path, monkeypatch
):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "unclassified.png"
    _write_png(source)
    store = ProjectStore(database_path=tmp_path / "unclassified-floor.sqlite3")
    project_id = store.create_project("Unclassified plan")
    store.import_plan_file(project_id, source)
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    messages = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *_args, **kwargs: messages.append(kwargs.get("text", _args[-1])),
    )
    monkeypatch.setattr(
        interactive_app,
        "EstimateInputDialog",
        lambda *_args, **_kwargs: pytest.fail(
            "Calculation must wait for page floor confirmation."
        ),
    )

    window.calculate()

    assert messages == [
        "Review and confirm a floor assignment for every plan page before calculating."
    ]
    window.close()
    store.close()


def test_shell_starts_on_projects_and_can_navigate():
    app = QApplication.instance() or QApplication([])
    window = EstimatingApp()
    assert window.windowTitle() == "Residential Construction Estimator"
    assert window.calculate_button.text() == "Calculate"
    window.navigate("Upload")
    assert window.nav_buttons["Upload"].isChecked()
    window.close()


def test_open_project_button_preserves_selected_project_id_for_import(tmp_path):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "projects.sqlite3"
    source = tmp_path / "plan.png"
    _write_png(source)

    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Open button project")
    window = EstimatingApp(project_store=store)
    window.selected_project_id = project_id

    window.open_project_button.click()

    assert window.current_project_id == project_id
    store.import_plan_file(window.current_project_id, source, page_count=1)
    assert len(store.list_plan_files(project_id)) == 1
    window.close()
    store.close()


def test_upload_checkbox_also_selects_its_file_row(tmp_path):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "projects.sqlite3"
    source = tmp_path / "plan.png"
    _write_png(source)

    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Checkbox project")
    store.import_plan_file(project_id, source)
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    window.show()
    app.processEvents()

    filename_item = window.plan_list.item(0, 0)
    rect = window.plan_list.visualItemRect(filename_item)
    QTest.mouseClick(
        window.plan_list.viewport(),
        Qt.MouseButton.LeftButton,
        pos=QPoint(rect.left() + 10, rect.center().y()),
    )
    app.processEvents()

    assert filename_item.checkState() == Qt.CheckState.Checked
    assert window.plan_list.currentRow() == 0
    assert [index.row() for index in window.plan_list.selectionModel().selectedRows()] == [0]
    window.plan_notes.setText("Check the uploaded plan.")
    window.plan_notes.returnPressed.emit()
    assert window.plan_list.item(0, 5).text() == "Check the uploaded plan."
    window.close()
    store.close()


def test_upload_notes_can_be_edited_and_deleted_and_notes_column_stretches(
    tmp_path, monkeypatch
):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "plan.png"
    _write_png(source)
    store = ProjectStore(database_path=tmp_path / "projects.sqlite3")
    project_id = store.create_project("Notes project")
    plan = store.import_plan_file(project_id, source)
    store.add_plan_note(project_id, plan["id"], "Long note " * 80)
    store.add_plan_note(project_id, plan["id"], "Note to remove")
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    window.plan_list.setCurrentCell(0, 0)
    window.show()
    app.processEvents()

    header = window.plan_list.horizontalHeader()
    assert header.sectionResizeMode(5) == QHeaderView.Stretch
    assert (
        header.sectionViewportPosition(5) + header.sectionSize(5)
        == window.plan_list.viewport().width()
    )
    assert (
        window.plan_list.rowHeight(0)
        > window.plan_list.verticalHeader().defaultSectionSize()
    )
    monkeypatch.setattr(QDialog, "exec", _edit_and_delete_selected_notes)
    window.manage_plan_notes_button.click()

    notes = store.list_plan_files(project_id)[0]["notes"]
    assert notes == "Edited note"
    assert window.plan_list.item(0, 5).text() == "Edited note"
    window.close()
    store.close()


def test_upload_list_is_scoped_to_active_project_and_restored(tmp_path):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "projects.sqlite3"
    first_source = tmp_path / "first-plan.pdf"
    second_source = tmp_path / "second-plan.png"
    _write_pdf(first_source)
    _write_png(second_source)

    store = ProjectStore(database_path=database_path)
    first_project = store.create_project("First project")
    second_project = store.create_project("Second project")
    store.import_plan_file(first_project, first_source, page_count=0)
    store.import_plan_file(second_project, second_source, page_count=1)

    window = EstimatingApp(project_store=store)
    assert window.project_list.columnCount() == 3
    assert window.project_list.horizontalHeaderItem(0).text() == "Project name"
    assert window.project_list.horizontalHeaderItem(1).text() == "Date created"
    assert window.project_list.horizontalHeaderItem(2).text() == "Date/time last updated"
    assert window.project_list.showGrid()
    assert window.project_list.item(0, 1).text()
    assert window.project_list.item(0, 2).text()
    window.open_project(first_project)
    assert window.plan_list.rowCount() == 1
    assert window.plan_list.item(0, 0).text() == "first-plan.pdf"
    assert window.plan_list.item(0, 2).text() == "2 pages"
    assert window.plan_list.item(0, 3).text() == format_file_size(first_source.stat().st_size)
    assert window.plan_list.showGrid()

    window.open_project(second_project)
    assert window.plan_list.rowCount() == 1
    assert window.plan_list.item(0, 0).text() == "second-plan.png"
    assert window.plan_list.item(0, 2).text() == "1 page"

    window.plan_list.setCurrentCell(0, 0)
    window.plan_notes.setText("Verify the wall dimensions.")
    window.plan_notes.returnPressed.emit()
    assert window.plan_list.item(0, 5).text() == "Verify the wall dimensions."
    window.close()
    store.close()

    reopened_store = ProjectStore(database_path=database_path)
    reopened_window = EstimatingApp(project_store=reopened_store)
    reopened_window.open_project(first_project)
    assert reopened_window.plan_list.rowCount() == 1
    assert reopened_window.plan_list.item(0, 0).text() == "first-plan.pdf"
    assert reopened_window.plan_list.item(0, 5).text() == ""
    reopened_window.open_project(second_project)
    assert reopened_window.plan_list.item(0, 5).text() == "Verify the wall dimensions."
    reopened_window.close()
    reopened_store.close()


def test_declining_page_consent_never_starts_an_api_request(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "approved-only-if-consented.png"
    _write_png(source)
    store = ProjectStore(database_path=tmp_path / "consent.sqlite3")
    project_id = store.create_project("Consent project")
    store.import_plan_file(project_id, source)
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    window.plan_list.item(0, 0).setCheckState(Qt.CheckState.Checked)
    requests = []

    monkeypatch.setattr(
        QDialog,
        "exec",
        _select_all_pages_and_approve,
    )
    monkeypatch.setattr(
        interactive_app.CopilotConsentDialog,
        "exec",
        lambda _dialog: QDialog.DialogCode.Rejected,
    )
    monkeypatch.setattr(
        interactive_app,
        "request_copilot_candidates",
        lambda *_args, **_kwargs: requests.append(True),
    )

    window.analyze_pages()

    assert requests == []
    assert window.analysis_worker is None
    assert "no plan data was sent" in window.process_status.text()
    window.close()
    store.close()


def test_page_selection_starts_unchecked_and_select_all_toggles_all_pages(
    tmp_path, monkeypatch
):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "two-page-plan.pdf"
    _write_pdf(source)
    store = ProjectStore(database_path=tmp_path / "page-selection.sqlite3")
    project_id = store.create_project("Page selection project")
    store.import_plan_file(project_id, source)
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)

    def inspect_dialog(dialog):
        table = dialog.findChild(QTableWidget, "analysisPageTable")
        select_all_button = dialog.findChild(
            QPushButton, "selectAllPagesButton"
        )
        assert table.rowCount() == 2
        assert [
            table.item(row, 0).checkState()
            for row in range(table.rowCount())
        ] == [Qt.CheckState.Unchecked, Qt.CheckState.Unchecked]

        select_all_button.click()
        assert [
            table.item(row, 0).checkState()
            for row in range(table.rowCount())
        ] == [Qt.CheckState.Checked, Qt.CheckState.Checked]
        assert select_all_button.text() == "Select None"

        select_all_button.click()
        assert [
            table.item(row, 0).checkState()
            for row in range(table.rowCount())
        ] == [Qt.CheckState.Unchecked, Qt.CheckState.Unchecked]
        assert select_all_button.text() == "Select All"
        table.item(1, 0).setCheckState(Qt.CheckState.Checked)
        assert select_all_button.text() == "Select All"
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", inspect_dialog)
    selected_pages = window._select_pages_for_analysis(
        store.list_plan_files(project_id)
    )

    assert [page["page_number"] for page in selected_pages] == [2]
    window.close()
    store.close()


def test_approved_pages_are_sent_and_saved_only_as_unconfirmed_candidates(
    tmp_path, monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "approved-plan.png"
    _write_png(source)
    store = ProjectStore(database_path=tmp_path / "approved-analysis.sqlite3")
    project_id = store.create_project("Approved analysis")
    plan = store.import_plan_file(project_id, source)
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    window.plan_list.item(0, 0).setCheckState(Qt.CheckState.Checked)
    consent_prompts = []
    sent_pages = []
    request_settings = []
    source_reference = f"{source.name}, page 1 (upload {plan['id']})"

    def approve_pages(dialog):
        if dialog.windowTitle() == "Select plan pages":
            return _accept_with_all_pages_selected(dialog)
        consent_prompts.append(dialog.page_list.text())
        assert dialog.findChild(
            QScrollArea, "copilotConsentPageScrollArea"
        ) is not None
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", approve_pages)
    def analyze(pages, model):
        sent_pages.extend(pages)
        request_settings.append(model)
        return [{
            "source_plan_id": plan["id"],
            "source_page": source_reference,
            "name": "Wall length",
            "value": "30",
            "unit": "ft",
            "evidence": "Visible dimension callout.",
            "uncertainty_status": "uncertain",
            "validation_error": "",
            "status": "confirmed",
        }]

    monkeypatch.setattr(interactive_app, "request_copilot_candidates", analyze)

    window.analyze_pages()
    worker = window.analysis_worker
    assert worker is not None
    assert worker.wait(5000)
    app.processEvents()

    assert len(sent_pages) == 1
    assert sent_pages[0].source_reference == source_reference
    assert request_settings[0]
    assert source_reference in consent_prompts[0]
    saved = store.list_candidate_observations(project_id)
    assert len(saved) == 1
    assert saved[0]["status"] == "unconfirmed"
    assert window.review_table.item(0, 5).text() == "Unconfirmed; uncertain"
    window.close()
    store.close()


def test_unconfirmed_candidates_are_shown_in_review_after_project_open(tmp_path):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "candidate-plan.png"
    _write_png(source)
    store = ProjectStore(database_path=tmp_path / "candidate-review.sqlite3")
    project_id = store.create_project("Review project")
    plan = store.import_plan_file(project_id, source)
    store.add_candidate_observations(project_id, [{
        "source_plan_id": plan["id"],
        "source_page": "candidate-plan.png — page 1",
        "name": "Wall length",
        "value": "30",
        "unit": "ft",
        "evidence": "Dimension line printed beside wall.",
        "uncertainty_status": "uncertain",
        "validation_error": "",
    }])

    window = EstimatingApp(project_store=store)
    window.open_project(project_id)

    assert window.review_table.rowCount() == 1
    assert window.review_table.item(0, 1).text() == "30"
    assert window.review_table.item(0, 2).text() == "ft"
    assert window.review_table.item(0, 5).text() == "Unconfirmed; uncertain"
    action_widget = window.review_table.cellWidget(0, 6)
    assert action_widget.findChildren(interactive_app.QPushButton)[0].text() == (
        "Review / confirm"
    )
    window.close()
    store.close()


def test_calculate_generates_selected_estimate_and_finalize_persists_it(
    tmp_path, monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "estimate-flow.sqlite3"
    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Estimate flow")
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)

    class SelectedEstimateDialog:
        def __init__(self, _measurements, _parent):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def selected_types(self):
            return ["Concrete slab", "Wall framing"]

        def manual_dimensions(self):
            return {}

    monkeypatch.setattr(
        interactive_app, "EstimateInputDialog", SelectedEstimateDialog
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *_args, **_kwargs: None)
    for key, name, value, unit in (
        ("footprint_length_ft", "Footprint length", 20, "ft"),
        ("footprint_width_ft", "Footprint width", 30, "ft"),
        ("slab_thickness_in", "Slab thickness", 4, "in"),
        ("wall_length_ft", "Wall length", 30, "ft"),
        ("stud_spacing_in", "Stud spacing", 16, "in"),
        (
            "framing_lumber_thickness_in",
            "Nominal framing lumber thickness",
            2,
            "in",
        ),
        (
            "framing_lumber_width_in",
            "Nominal framing lumber width",
            4,
            "in",
        ),
    ):
        store.save_measurement(
            project_id, name, value, unit, "plan.pdf — page 1",
            "Confirmed dimension", key,
        )

    window.calculate()

    assert window.stack.currentWidget() == window.estimate_page
    assert window.estimate_table.rowCount() == 3
    assert window.estimate_table.item(0, 0).text() == "Concrete"
    assert window.estimate_table.item(0, 2).text() == "200 ft³ / 7.41 yd³"
    assert window.estimate_table.item(0, 6).text() == "plan.pdf — page 1"
    assert window.estimate_table.item(1, 0).text() == "Wood framing"
    assert window.estimate_table.item(1, 1).text() == "Studs"
    assert window.estimate_table.item(1, 2).text() == "82.33"
    assert window.estimate_table.item(1, 4).text() == "86.45"
    assert window.estimate_table.item(0, 8).text() == "Draft"
    assert store.get_estimate(project_id)["status"] == "draft"

    window.finalize_estimate()

    assert store.get_estimate(project_id)["status"] == "finalized"
    assert window.estimate_table.item(0, 8).text() == "Finalized"
    assert not window.finalize_button.isEnabled()
    window.close()
    store.close()

    reopened_store = ProjectStore(database_path=database_path)
    reopened_window = EstimatingApp(project_store=reopened_store)
    reopened_window.open_project(project_id)
    assert reopened_window.estimate_table.rowCount() == 3
    assert reopened_window.estimate_table.item(1, 1).text() == "Studs"
    assert reopened_window.estimate_table.item(0, 8).text() == "Finalized"
    reopened_window.close()
    reopened_store.close()


def test_calculate_prompts_for_and_saves_dimensions_missing_from_the_plan(
    tmp_path, monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    store = ProjectStore(database_path=tmp_path / "missing-dimensions.sqlite3")
    project_id = store.create_project("Missing dimensions")
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    store.save_measurement(
        project_id, "Footprint length", 30, "ft", "plan.pdf — page 1",
        "Exterior dimension", "footprint_length_ft",
    )
    store.save_measurement(
        project_id, "Footprint width", 40, "ft", "plan.pdf — page 1",
        "Exterior dimension", "footprint_width_ft",
    )

    class SelectedEstimateDialog:
        def __init__(self, _measurements, _parent):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def selected_types(self):
            return ["Wall sheathing"]

        def manual_dimensions(self):
            return {"wall_height_ft": 9}

    monkeypatch.setattr(
        interactive_app, "EstimateInputDialog", SelectedEstimateDialog
    )

    window.calculate()

    assert window.estimate_table.rowCount() == 1
    assert window.estimate_table.item(0, 1).text() == "Wall sheathing"
    assert window.estimate_table.item(0, 2).text() == "40"
    assert window.estimate_table.item(0, 4).text() == "42"
    saved = {
        item["dimension_key"]: item
        for item in store.list_measurements(project_id)
    }
    assert saved["wall_height_ft"]["value"] == 9
    assert "sheet_area_ft2" not in saved
    assert saved["wall_height_ft"]["source_page"] == "Estimator input"
    assert "Estimator specified" in window.estimate_table.item(0, 6).text()
    window.close()
    store.close()
