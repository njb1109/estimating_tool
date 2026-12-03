import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGraphicsDropShadowEffect,
    QMessageBox,
)
from PySide6.QtTest import QTest

from estimating_tool.app import EstimatorMainWindow
from estimating_tool.interactive_app import (
    MeasurementDialog,
    PageSelectionDialog,
)
from estimating_tool.plan_preprocessing import PreparedPage
from PIL import Image


class AppInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temporary_directory.name) / "app-data"
        self.window = EstimatorMainWindow(self.data_dir)

    def tearDown(self) -> None:
        self.window.close()
        self.temporary_directory.cleanup()

    def _create_project(self) -> str:
        with patch(
            "estimating_tool.interactive_app.QInputDialog.getText",
            return_value=("Acceptance Project", True),
        ):
            self.window.create_project_button.click()
        self.assertIsNotNone(self.window.current_project_id)
        self.assertIs(self.window.pages.currentWidget(), self.window.upload_page)
        self.assertEqual(self.window.nav_buttons.checkedId(), 1)
        return str(self.window.current_project_id)

    def _enter_measurement(self, name: str, value: str, unit: str) -> None:
        dialog = MeasurementDialog(self.window, [])
        dialog.name.setCurrentText(name)
        dialog.value.setText(value)
        dialog.unit.setCurrentText(unit)
        with (
            patch(
                "estimating_tool.interactive_app.MeasurementDialog",
                return_value=dialog,
            ),
            patch.object(dialog, "exec", return_value=QDialog.DialogCode.Accepted),
        ):
            self.window.add_measurement_button.click()

    def _select_project_row(self, project_id: str) -> int:
        for row in range(self.window.recent_projects.rowCount()):
            item = self.window.recent_projects.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == project_id:
                self.window.recent_projects.selectRow(row)
                self.app.processEvents()
                return row
        self.fail(f"Project {project_id} is missing from the project list.")

    def test_primary_buttons_get_a_highlighted_hover_border_in_both_themes(self) -> None:
        for theme, focus_color in (
            ("light", "#1d4ed8"),
            ("dark", "#58a6ff"),
        ):
            with self.subTest(theme=theme):
                stylesheet = self.window.theme_stylesheet(theme)
                self.assertIn("QPushButton#primaryButton:hover", stylesheet)
                self.assertIn(f"border: 2px solid {focus_color}", stylesheet)

    def test_page_selection_requires_an_explicit_page_choice(self) -> None:
        pages = (
            PreparedPage(Path("plans.pdf"), 1, Path("page1.png"), 100, 100),
            PreparedPage(Path("plans.pdf"), 2, Path("page2.png"), 100, 100),
        )
        dialog = PageSelectionDialog(self.window, pages)

        self.assertEqual(dialog.selected_pages(), ())
        self.assertFalse(dialog._accept_button.isEnabled())

        selected_item = dialog.page_list.item(1)
        self.assertIsNotNone(selected_item)
        assert selected_item is not None
        selected_item.setCheckState(Qt.CheckState.Checked)

        self.assertEqual(dialog.selected_pages(), (pages[1],))
        self.assertTrue(dialog._accept_button.isEnabled())
        self.assertEqual(dialog._accept_button.text(), "Prepare Selected Pages")

    def test_page_row_clicks_toggle_multiple_pages(self) -> None:
        pages = (
            PreparedPage(Path("plans.pdf"), 1, Path("page1.png"), 100, 100),
            PreparedPage(Path("plans.pdf"), 2, Path("page2.png"), 100, 100),
        )
        dialog = PageSelectionDialog(self.window, pages)
        dialog.show()
        self.app.processEvents()

        for index in (0, 1):
            item = dialog.page_list.item(index)
            self.assertIsNotNone(item)
            assert item is not None
            QTest.mouseClick(
                dialog.page_list.viewport(),
                Qt.MouseButton.LeftButton,
                pos=dialog.page_list.visualItemRect(item).center(),
            )

        self.assertEqual(dialog.selected_pages(), pages)
        self.assertTrue(dialog.isVisible())
        self.assertTrue(dialog._accept_button.isEnabled())

        first_item = dialog.page_list.item(0)
        self.assertIsNotNone(first_item)
        assert first_item is not None
        QTest.mouseClick(
            dialog.page_list.viewport(),
            Qt.MouseButton.LeftButton,
            pos=dialog.page_list.visualItemRect(first_item).center(),
        )
        self.assertEqual(dialog.selected_pages(), (pages[1],))

        dialog._accept_button.click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertFalse(dialog.isVisible())

    def test_declining_page_handoff_copies_nothing_and_does_not_open_claude(self) -> None:
        self._create_project()
        image_path = Path(self.temporary_directory.name) / "prepared.png"
        image_path.write_bytes(b"prepared page")
        page = PreparedPage(
            Path("plans.pdf"), 4, image_path, 100, 100
        )

        with (
            patch(
                "estimating_tool.interactive_app.QMessageBox.question",
                return_value=QMessageBox.StandardButton.No,
            ),
            patch("estimating_tool.interactive_app.QDesktopServices.openUrl") as open_url,
        ):
            self.window._prepare_selected_pages_for_claude((page,))

        self.assertFalse(
            self.window.store.selected_pages_dir(
                str(self.window.current_project_id)
            ).exists()
        )
        open_url.assert_not_called()
        self.assertIn("declined", self.window.processing_status.text().lower())

    def test_approved_page_handoff_copies_only_selected_pages(self) -> None:
        self._create_project()
        first_image = Path(self.temporary_directory.name) / "first.png"
        first_image.write_bytes(b"first page")
        selected_page = PreparedPage(
            Path("plans.pdf"), 4, first_image, 100, 100
        )

        with (
            patch(
                "estimating_tool.interactive_app.QMessageBox.question",
                return_value=QMessageBox.StandardButton.Yes,
            ) as confirm,
            patch(
                "estimating_tool.interactive_app.QDesktopServices.openUrl",
                return_value=True,
            ) as open_url,
            patch.object(self.window, "_show_info") as show_info,
        ):
            self.window._prepare_selected_pages_for_claude((selected_page,))

        output_dir = self.window.store.selected_pages_dir(
            str(self.window.current_project_id)
        )
        copied_pages = list(output_dir.rglob("*.png"))
        self.assertEqual(len(copied_pages), 1)
        self.assertEqual(copied_pages[0].read_bytes(), b"first page")
        self.assertIn("page 4", confirm.call_args.args[2].lower())
        self.assertNotIn("page 5", confirm.call_args.args[2].lower())
        self.assertEqual(
            open_url.call_args.args[0].toString(),
            "https://claude.ai/new",
        )
        self.assertIn("manually attach", show_info.call_args.args[0])

    def test_buttons_create_edit_recalculate_finalize_and_export(self) -> None:
        project_id = self._create_project()
        self.assertEqual(self.window.recalculate_button.text(), "Calculate")
        self.window.store.create_project("Another Project")
        self.window.refresh_recent_projects()
        self.window.pages.setCurrentWidget(self.window.project_page)

        selected_row = -1
        for row in range(self.window.recent_projects.rowCount()):
            item = self.window.recent_projects.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == project_id:
                selected_row = row
                break
        self.assertGreaterEqual(selected_row, 0)
        self.assertFalse(self.window.open_project_button.isEnabled())
        self.assertIsNone(self.window.open_project_button.graphicsEffect())
        self.window.recent_projects.selectRow(selected_row)
        self.app.processEvents()
        self.assertTrue(self.window.open_project_button.isEnabled())
        effect = self.window.open_project_button.graphicsEffect()
        self.assertIsInstance(effect, QGraphicsDropShadowEffect)
        if isinstance(effect, QGraphicsDropShadowEffect):
            self.assertGreater(effect.blurRadius(), 0)

        with patch(
            "estimating_tool.interactive_app.QInputDialog.getItem",
        ) as get_item:
            self.window.open_project_button.click()
        get_item.assert_not_called()
        self.assertEqual(self.window.current_project_id, project_id)
        self.assertIs(self.window.pages.currentWidget(), self.window.upload_page)
        self.assertEqual(self.window.nav_buttons.checkedId(), 1)
        self.assertFalse(self.window.open_project_button.isEnabled())
        self.assertIsNone(self.window.open_project_button.graphicsEffect())

        self.window.pages.setCurrentWidget(self.window.review_page)
        self._enter_measurement("Slab length", "20", "ft")
        self._enter_measurement("Slab width", "30", "ft")
        self._enter_measurement("Slab thickness", "4", "in")

        self.window.recalculate_button.click()
        self.assertEqual(self.window.recalculate_button.text(), "Recalculate")
        self.assertTrue(self.window.finalize_button.isEnabled())
        self.assertEqual(self.window.estimate_progress.value(), 100)
        self.assertEqual(
            self.window.estimate_progress.format(),
            "Recalculation complete",
        )
        estimate_item = self.window.estimate_table.item(0, 4)
        self.assertIsNotNone(estimate_item)
        assert estimate_item is not None
        self.assertEqual(
            estimate_item.text(),
            "206 ft³ / 7.63 yd³",
        )

        self.window.pages.setCurrentWidget(self.window.review_page)
        value_item = self.window.review_table.item(0, 1)
        self.assertIsNotNone(value_item)
        assert value_item is not None
        value_item.setText("25")
        self.assertEqual(self.window.recalculate_button.text(), "Recalculate")
        self.assertFalse(self.window.finalize_button.isEnabled())
        self.assertEqual(self.window.estimate_progress.value(), 0)
        self.assertEqual(
            self.window.estimate_progress.format(),
            "Needs recalculation",
        )
        self.window.recalculate_button.click()
        self.assertEqual(self.window.recalculate_button.text(), "Recalculate")
        self.assertFalse(self.window.finalize_button.isEnabled())
        self.window.pages.setCurrentWidget(self.window.review_page)
        self.window.review_table.selectRow(0)
        self.window.confirm_measurement_button.click()
        self.assertEqual(self.window.pages.currentIndex(), 3)
        self.assertEqual(self.window.nav_buttons.checkedId(), 3)
        self.assertTrue(self.window.finalize_button.isEnabled())

        with patch(
            "estimating_tool.interactive_app.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.finalize_button.click()
        self.assertTrue(self.window.export_csv_button.isEnabled())

        export_path = Path(self.temporary_directory.name) / "estimate.csv"
        pdf_path = Path(self.temporary_directory.name) / "estimate.pdf"
        with (
            patch(
                "estimating_tool.interactive_app.QFileDialog.getSaveFileName",
                return_value=(str(export_path), "CSV files (*.csv)"),
            ),
            patch.object(self.window, "_show_info"),
        ):
            self.window.export_csv_button.click()
        self.assertTrue(export_path.is_file())
        self.assertIn("257.5 ft³ / 9.54 yd³", export_path.read_text(encoding="utf-8-sig"))
        self.assertEqual(
            self.window.store.get_project(project_id)["finalized"], 1
        )

        with (
            patch(
                "estimating_tool.interactive_app.QFileDialog.getSaveFileName",
                return_value=(str(pdf_path), "PDF files (*.pdf)"),
            ),
            patch.object(self.window, "_show_info"),
        ):
            self.window.export_pdf_button.click()
        self.assertTrue(pdf_path.is_file())
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF"))

        self.window.pages.setCurrentWidget(self.window.project_page)
        self._select_project_row(project_id)
        self.assertTrue(self.window.delete_project_button.isEnabled())
        with patch(
            "estimating_tool.interactive_app.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.delete_project_button.click()
        self.assertIsNone(self.window.current_project_id)
        self.assertIs(self.window.pages.currentWidget(), self.window.project_page)
        self.assertFalse(self.window.export_csv_button.isEnabled())
        self.assertFalse(self.window.export_pdf_button.isEnabled())

    def test_calculate_label_tracks_prior_estimates_per_project(self) -> None:
        project_id = self._create_project()
        self.assertEqual(self.window.recalculate_button.text(), "Calculate")
        for name, value, unit in (
            ("Slab length", "20", "ft"),
            ("Slab width", "30", "ft"),
            ("Slab thickness", "4", "in"),
        ):
            self.window.store.add_measurement(
                project_id,
                name=name,
                value=value,
                unit=unit,
                source_page=None,
                source_path=None,
                evidence="Entered by estimator.",
                status="Confirmed",
            )

        self.window.recalculate_button.click()
        self.assertEqual(self.window.recalculate_button.text(), "Recalculate")

        self.window._calculated_project_ids.clear()
        self.assertTrue(self.window._load_project(project_id))
        self.assertEqual(self.window.recalculate_button.text(), "Recalculate")

        new_project = self.window.store.create_project("Uncalculated Project")
        self.assertTrue(self.window._load_project(str(new_project["id"])))
        self.assertEqual(self.window.recalculate_button.text(), "Calculate")

    def test_unopened_project_can_be_deleted_from_project_list(self) -> None:
        active_project_id = self._create_project()
        unopened_project = self.window.store.create_project("Unopened Project")
        unopened_project_id = str(unopened_project["id"])
        self.window.refresh_recent_projects()
        self.window.pages.setCurrentWidget(self.window.project_page)

        self._select_project_row(unopened_project_id)
        self.assertTrue(self.window.delete_project_button.isEnabled())
        self.assertEqual(self.window.current_project_id, active_project_id)

        with patch(
            "estimating_tool.interactive_app.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.delete_project_button.click()

        with self.assertRaises(KeyError):
            self.window.store.get_project(unopened_project_id)
        self.assertEqual(self.window.current_project_id, active_project_id)
        self.assertFalse(self.window.delete_project_button.isEnabled())

    def test_confirming_partial_measurement_opens_incomplete_estimate(self) -> None:
        project_id = self._create_project()
        self.window.store.add_measurement(
            project_id,
            name="Slab length",
            value="20",
            unit="ft",
            source_page=None,
            source_path=None,
            evidence="Dimension label visible.",
            status="Needs confirmation",
        )
        self.window._refresh_review_table()
        self.window.review_table.selectRow(0)

        with patch.object(self.window, "_show_info") as show_info:
            self.window.confirm_measurement_button.click()

        self.assertEqual(self.window.pages.currentIndex(), 3)
        self.assertEqual(self.window.estimate_table.rowCount(), 1)
        status_item = self.window.estimate_table.item(0, 8)
        self.assertIsNotNone(status_item)
        assert status_item is not None
        self.assertEqual(status_item.text(), "Incomplete")
        self.assertFalse(self.window.finalize_button.isEnabled())
        show_info.assert_not_called()

    def test_incomplete_wall_sheathing_explains_disabled_estimate_actions(self) -> None:
        project_id = self._create_project()
        for name, value, unit in (
            ("Wall length", "30", "ft"),
            ("Wall height", "9", "ft"),
            ("Stud spacing", "16", "in on center"),
        ):
            self.window.store.add_measurement(
                project_id,
                name=name,
                value=value,
                unit=unit,
                source_page=None,
                source_path=None,
                evidence="Entered by estimator.",
                status="Confirmed",
            )

        self.window.recalculate_button.click()

        wall_sheets_row = next(
            row
            for row in range(self.window.estimate_table.rowCount())
            if self.window.estimate_table.item(row, 1).text() == "Wall sheets"
        )
        assumptions = self.window.estimate_table.item(wall_sheets_row, 7)
        self.assertIsNotNone(assumptions)
        assert assumptions is not None
        self.assertIn("Footprint length", assumptions.text())
        self.assertFalse(self.window.finalize_button.isEnabled())
        self.assertFalse(self.window.export_pdf_button.isEnabled())
        self.assertFalse(self.window.export_csv_button.isEnabled())
        self.assertIn("Resolve or explicitly exclude incomplete items", self.window.estimate_action_hint.text())
        self.assertIn("PDF and CSV exports require a finalized estimate", self.window.estimate_action_hint.text())
        self.assertIn("QPushButton#primaryButton:disabled", self.window.theme_stylesheet("light"))
        self.assertIn("QPushButton#primaryButton:disabled", self.window.theme_stylesheet("dark"))

    def test_confirming_unsupported_measurement_explains_empty_estimate(self) -> None:
        project_id = self._create_project()
        self.window.store.add_measurement(
            project_id,
            name="Exterior dimension",
            value="20",
            unit="ft",
            source_page=None,
            source_path=None,
            evidence="Dimension entered by estimator.",
            status="Needs confirmation",
        )
        self.window._refresh_review_table()
        self.window.review_table.selectRow(0)

        self.window.confirm_measurement_button.click()

        self.assertIs(
            self.window.pages.currentWidget(),
            self.window.estimate_page,
        )
        self.assertEqual(self.window.estimate_table.rowCount(), 0)
        self.assertFalse(self.window.estimate_empty_state.isHidden())
        self.assertIn(
            "no supported estimate outputs were found",
            self.window.estimate_empty_state.text(),
        )

    def test_recalculate_updates_progress_through_estimate_steps(self) -> None:
        from estimating_tool.estimates import build_estimate

        project_id = self._create_project()
        for name, value, unit in (
            ("Slab length", "20", "ft"),
            ("Slab width", "30", "ft"),
            ("Slab thickness", "4", "in"),
        ):
            self.window.store.add_measurement(
                project_id,
                name=name,
                value=value,
                unit=unit,
                source_page=None,
                source_path=None,
                evidence="Entered by estimator.",
                status="Confirmed",
            )

        def verify_calculation_progress(measurements):
            self.assertEqual(self.window.estimate_progress.value(), 45)
            self.assertEqual(
                self.window.estimate_progress.format(),
                "Calculating quantities",
            )
            self.assertIs(
                self.window.pages.currentWidget(),
                self.window.estimate_page,
            )
            return build_estimate(measurements)

        with patch(
            "estimating_tool.interactive_app.build_estimate",
            side_effect=verify_calculation_progress,
        ):
            self.window.recalculate_button.click()

        self.assertEqual(self.window.estimate_progress.value(), 100)
        self.assertEqual(
            self.window.estimate_progress.format(),
            "Recalculation complete",
        )

    def test_recalculate_failure_is_reported_in_progress_bar(self) -> None:
        self._create_project()

        with (
            patch(
                "estimating_tool.interactive_app.build_estimate",
                side_effect=ValueError("invalid measurements"),
            ),
            patch.object(self.window, "_show_error") as show_error,
        ):
            self.window.recalculate_button.click()

        self.assertEqual(self.window.estimate_progress.value(), 0)
        self.assertEqual(
            self.window.estimate_progress.format(),
            "Recalculation failed",
        )
        show_error.assert_called_once_with(
            "Could not recalculate the estimate: invalid measurements"
        )

    def test_plan_upload_and_remove_buttons_update_local_project(self) -> None:
        project_id = self._create_project()
        source = Path(self.temporary_directory.name) / "sheet.png"
        Image.new("RGB", (10, 10), color="white").save(source)

        with patch(
            "estimating_tool.interactive_app.QFileDialog.getOpenFileNames",
            return_value=([str(source)], ""),
        ):
            self.window.add_files_button.click()
        plans = self.window.store.list_plans(project_id)
        self.assertEqual(len(plans), 1)

        self.window.plan_list.setCurrentRow(0)
        self.window.remove_plan_button.click()
        self.assertEqual(self.window.store.list_plans(project_id), [])

    def test_corrupt_plan_is_rejected_without_storing_it(self) -> None:
        project_id = self._create_project()
        source = Path(self.temporary_directory.name) / "corrupt.png"
        source.write_bytes(b"not an image")

        with (
            patch(
                "estimating_tool.interactive_app.QFileDialog.getOpenFileNames",
                return_value=([str(source)], ""),
            ),
            patch.object(self.window, "_show_error") as show_error,
        ):
            self.window.add_files_button.click()

        self.assertEqual(self.window.store.list_plans(project_id), [])
        self.assertIn("Could not read image", show_error.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
