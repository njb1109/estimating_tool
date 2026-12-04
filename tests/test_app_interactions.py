import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter, QPdfWriter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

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
