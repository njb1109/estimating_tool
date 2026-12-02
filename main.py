import sys

from PySide6.QtWidgets import QApplication

from estimating_tool.app import EstimatorMainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Residential Estimator")
    window = EstimatorMainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
