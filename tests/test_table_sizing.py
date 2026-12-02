import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem

from estimating_tool.app import EstimatorMainWindow


class TableSizingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_review_and_estimate_tables_expand_for_new_content(self) -> None:
        window = EstimatorMainWindow()
        window.resize(1180, 760)
        window.show()

        for page_index, label in ((2, "Review"), (3, "Estimate")):
            with self.subTest(section=label):
                window.pages.setCurrentIndex(page_index)
                self.app.processEvents()
                table = window.pages.widget(page_index).findChild(QTableWidget)
                initial_width = table.columnWidth(1)

                table.insertRow(table.rowCount())
                table.setItem(
                    table.rowCount() - 1,
                    1,
                    QTableWidgetItem("Additional information " * 8),
                )
                self.app.processEvents()

                self.assertGreater(table.columnWidth(1), initial_width)
                self.assertEqual(
                    table.horizontalScrollBarPolicy(),
                    Qt.ScrollBarAsNeeded,
                )
                self.assertEqual(table.textElideMode(), Qt.ElideNone)
                self.assertGreater(table.horizontalScrollBar().maximum(), 0)

        window.close()


if __name__ == "__main__":
    unittest.main()
