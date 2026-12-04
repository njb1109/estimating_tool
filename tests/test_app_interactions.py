import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from estimating_tool.interactive_app import EstimatingApp
from estimating_tool.project_store import ProjectStore


def test_shell_starts_on_projects_and_can_navigate():
    app = QApplication.instance() or QApplication([])
    window = EstimatingApp()
    assert window.windowTitle() == "Residential Construction Estimator"
    assert window.calculate_button.text() == "Calculate"
    window.navigate("Upload")
    assert window.nav_buttons["Upload"].isChecked()
    window.close()


def test_upload_list_is_scoped_to_active_project_and_restored(tmp_path):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "projects.sqlite3"
    first_source = tmp_path / "first-plan.pdf"
    second_source = tmp_path / "second-plan.png"
    first_source.write_bytes(b"first project plan")
    second_source.write_bytes(b"second project plan")

    store = ProjectStore(database_path=database_path)
    first_project = store.create_project("First project")
    second_project = store.create_project("Second project")
    store.import_plan_file(first_project, first_source)
    store.import_plan_file(second_project, second_source)

    window = EstimatingApp(project_store=store)
    window.open_project(first_project)
    assert [
        window.plan_list.item(i).data(Qt.UserRole + 1)
        for i in range(window.plan_list.count())
    ] == ["first-plan.pdf"]

    window.open_project(second_project)
    assert [
        window.plan_list.item(i).data(Qt.UserRole + 1)
        for i in range(window.plan_list.count())
    ] == ["second-plan.png"]
    window.close()
    store.close()

    reopened_store = ProjectStore(database_path=database_path)
    reopened_window = EstimatingApp(project_store=reopened_store)
    reopened_window.open_project(first_project)
    assert reopened_window.plan_list.count() == 1
    assert reopened_window.plan_list.item(0).data(Qt.UserRole + 1) == "first-plan.pdf"
    reopened_window.close()
    reopened_store.close()
