import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from estimating_tool.interactive_app import EstimatingApp


def test_shell_starts_on_projects_and_can_navigate():
    app = QApplication.instance() or QApplication([])
    window = EstimatingApp()
    assert window.windowTitle() == "Residential Construction Estimator"
    assert window.calculate_button.text() == "Calculate"
    window.navigate("Upload")
    assert window.nav_buttons["Upload"].isChecked()
    window.close()
