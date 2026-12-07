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


def test_app_has_no_local_estimate_calculation_action():
    app = QApplication.instance() or QApplication([])
    window = EstimatingApp()
    assert not hasattr(window, "calculate_button")
    assert window.findChild(QPushButton, "calculateButton") is None
    assert window.analyze_button.text() == "Estimate from Selected Pages"
    window.close()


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


def test_shell_starts_on_projects_and_can_navigate():
    app = QApplication.instance() or QApplication([])
    window = EstimatingApp()
    assert window.windowTitle() == "Residential Construction Estimator"
    assert not hasattr(window, "calculate_button")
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
        "request_copilot_estimate",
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


def test_approved_pages_are_sent_and_saved_as_draft_ai_estimate(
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
        return {
            "items": [{
                "group": "Concrete",
                "item": "Footing concrete",
                "base_quantity": "10 yd³",
                "waste_factor": "3%",
                "final_quantity": "10.3 yd³",
                "unit": "yd³",
                "source_page": source_reference,
                "assumptions": "Footing dimensions from the plan.",
                "complete": True,
                "reviewed": False,
                "clarification": "",
            }],
            "clarifications": [],
        }

    monkeypatch.setattr(interactive_app, "request_copilot_estimate", analyze)

    window.analyze_pages()
    worker = window.analysis_worker
    assert worker is not None
    assert worker.wait(5000)
    app.processEvents()

    assert len(sent_pages) == 1
    assert sent_pages[0].source_reference == source_reference
    assert request_settings[0]
    assert source_reference in consent_prompts[0]
    saved = store.get_estimate(project_id)
    assert saved["status"] == "draft"
    assert saved["items"][0]["final_quantity"] == "10.3 yd³"
    assert saved["items"][0]["reviewed"] is False
    assert window.review_table.item(0, 0).text() == "Concrete"
    assert not window.review_table.cellWidget(0, 8).isChecked()
    window.close()
    store.close()


def test_ai_estimate_requires_line_review_before_finalize_and_persists_it(
    tmp_path, monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "estimate-flow.sqlite3"
    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Estimate flow")
    items = [{
        "group": "Concrete",
        "item": "Slab concrete",
        "base_quantity": "200 ft³",
        "waste_factor": "3%",
        "final_quantity": "206 ft³",
        "unit": "ft³",
        "source_page": "plan.pdf, page 1 (upload 1)",
        "assumptions": "20 ft × 30 ft × 4 in; 3% waste.",
        "complete": True,
        "reviewed": False,
        "clarification": "",
    }, {
        "group": "Wood framing",
        "item": "Lumber",
        "base_quantity": "100 board feet",
        "waste_factor": "5%",
        "final_quantity": "105 board feet",
        "unit": "board feet",
        "source_page": "plan.pdf, page 1 (upload 1)",
        "assumptions": "Framing schedule.",
        "complete": True,
        "reviewed": False,
        "clarification": "",
    }]
    store.save_estimate(project_id, items)
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    monkeypatch.setattr(
        QMessageBox, "information", lambda *_args, **_kwargs: None
    )

    assert window.review_table.rowCount() == 2
    assert window.review_table.item(0, 2).text() == "200 ft³"
    assert window.review_table.item(1, 5).text() == "board feet"
    assert window.review_table.cellWidget(0, 8).isEnabled()
    assert window.estimate_table.item(0, 8).text() == "Needs review"
    assert store.get_estimate(project_id)["status"] == "draft"
    assert not window.finalize_button.isEnabled()

    window.review_table.cellWidget(0, 8).click()
    assert not window.finalize_button.isEnabled()
    window.review_table.cellWidget(1, 8).click()
    assert window.finalize_button.isEnabled()
    window.finalize_button.click()

    assert store.get_estimate(project_id)["status"] == "finalized"
    assert window.estimate_table.item(0, 8).text() == "Finalized"
    assert not window.finalize_button.isEnabled()
    assert window.export_pdf_button.isEnabled()
    window.close()
    store.close()

    reopened_store = ProjectStore(database_path=database_path)
    reopened_window = EstimatingApp(project_store=reopened_store)
    reopened_window.open_project(project_id)
    assert reopened_window.estimate_table.rowCount() == 2
    assert reopened_window.estimate_table.item(1, 1).text() == "Lumber"
    assert reopened_window.estimate_table.item(0, 8).text() == "Finalized"
    reopened_window.close()
    reopened_store.close()


def test_incomplete_ai_estimate_with_questions_cannot_be_finalized(
    tmp_path, monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    store = ProjectStore(database_path=tmp_path / "incomplete-estimate.sqlite3")
    project_id = store.create_project("Incomplete estimate")
    store.save_estimate(
        project_id,
        [{
            "group": "Concrete",
            "item": "Footing concrete",
            "base_quantity": "Incomplete",
            "waste_factor": "3%",
            "final_quantity": "Incomplete",
            "unit": "yd³",
            "source_page": "plan.pdf, page 1 (upload 1)",
            "assumptions": "Footing depth is not shown.",
            "complete": False,
            "reviewed": False,
            "clarification": "What footing depth is specified?",
        }],
        clarifications=["What footing depth is specified?"],
    )
    window = EstimatingApp(project_store=store)
    window.open_project(project_id)
    monkeypatch.setattr(
        QMessageBox, "information", lambda *_args, **_kwargs: None
    )

    assert not window.review_table.cellWidget(0, 8).isEnabled()
    assert not window.finalize_button.isEnabled()
    assert "What footing depth is specified?" in window.empty_state.text()
    window.finalize_estimate()
    assert store.get_estimate(project_id)["status"] == "draft"

    window.close()
    store.close()
