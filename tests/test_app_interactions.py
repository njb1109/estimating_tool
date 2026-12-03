import os
import tempfile
import threading
import time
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
    AnalysisWorker,
    MeasurementDialog,
    PageSelectionDialog,
)
from estimating_tool.model_adapter import LocalModelTimeoutError
from estimating_tool.observations import CandidateObservation, ObservationType, Unit
from estimating_tool.plan_preprocessing import PreparedPage, PreprocessingResult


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
        self.assertEqual(dialog._accept_button.text(), "Analyze Selected Pages")

    def test_page_row_clicks_toggle_multiple_pages_until_analysis_is_started(self) -> None:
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

    def test_analysis_worker_analyzes_only_selected_pages(self) -> None:
        pages = (
            PreparedPage(Path("plans.pdf"), 1, Path("page1.png"), 100, 100),
            PreparedPage(Path("plans.pdf"), 2, Path("page2.png"), 100, 100),
        )
        analyzed_pages: list[PreparedPage] = []

        class FakeAdapter:
            def analyze_page(self, page: PreparedPage) -> tuple[()]:
                analyzed_pages.append(page)
                return ()

        adapter = FakeAdapter()
        worker = AnalysisWorker(
            [Path("plans.pdf")],
            Path("prepared"),
            threading.Event(),
        )
        results: list[object] = []
        worker.pages_prepared.connect(
            lambda _: worker.set_selected_pages((pages[1],))
        )
        worker.completed.connect(results.append)

        with (
            patch(
                "estimating_tool.interactive_app.prepare_plan_pages",
                return_value=PreprocessingResult(pages, ()),
            ),
            patch("estimating_tool.interactive_app.Qwen3VLRuntime"),
            patch(
                "estimating_tool.interactive_app.LocalModelAdapter",
                return_value=adapter,
            ),
        ):
            worker.run()

        self.assertEqual(analyzed_pages, [pages[1]])
        self.assertEqual(len(results), 1)

    def test_timed_out_page_keeps_successful_results_and_app_running(self) -> None:
        project_id = self._create_project()
        source = Path(self.temporary_directory.name) / "plans.pdf"
        source.write_bytes(b"placeholder PDF")
        plan = self.window.store.add_plan(project_id, source)
        stored_source = Path(str(plan["path"]))
        pages = (
            PreparedPage(stored_source, 1, Path("page1.png"), 100, 100),
            PreparedPage(stored_source, 2, Path("page2.png"), 100, 100),
        )
        candidate = CandidateObservation(
            observation_type=ObservationType.DIMENSION,
            value=20,
            unit=Unit.FEET,
            source_page=1,
            source_region=None,
            confidence=0.8,
            evidence_note="Visible dimension label.",
            model_version="fake-local-model",
        )

        class FakeAdapter:
            def analyze_page(
                self,
                page: PreparedPage,
            ) -> tuple[CandidateObservation, ...]:
                if page.source_page == 2:
                    raise LocalModelTimeoutError("Local vision processing timed out.")
                return (candidate,)

        class FakeSelectionDialog:
            def __init__(self, *_: object) -> None:
                pass

            def exec(self) -> QDialog.DialogCode:
                return QDialog.DialogCode.Accepted

            def selected_pages(self) -> tuple[PreparedPage, ...]:
                return pages

        with (
            patch(
                "estimating_tool.interactive_app.prepare_plan_pages",
                return_value=PreprocessingResult(pages, ()),
            ),
            patch("estimating_tool.interactive_app.Qwen3VLRuntime"),
            patch(
                "estimating_tool.interactive_app.LocalModelAdapter",
                return_value=FakeAdapter(),
            ),
            patch(
                "estimating_tool.interactive_app.PageSelectionDialog",
                side_effect=FakeSelectionDialog,
            ),
            patch.object(self.window, "_show_warning") as show_warning,
        ):
            self.window.start_processing()
            deadline = time.monotonic() + 10
            while self.window._analysis_thread is not None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)

        self.assertIsNone(self.window._analysis_thread)
        self.assertTrue(self.window.process_plans_button.isEnabled())
        self.assertEqual(
            [
                (record["name"], record["value"], record["source_page"])
                for record in self.window.store.list_measurements(project_id)
            ],
            [("Dimension", "20", 1)],
        )
        self.assertIn("page 2", show_warning.call_args.args[1])

    def test_cancelling_page_selection_skips_model_inference(self) -> None:
        pages = (
            PreparedPage(Path("plans.pdf"), 1, Path("page1.png"), 100, 100),
        )
        worker = AnalysisWorker(
            [Path("plans.pdf")],
            Path("prepared"),
            threading.Event(),
        )
        worker.pages_prepared.connect(lambda _: worker.set_selected_pages(()))

        with (
            patch(
                "estimating_tool.interactive_app.prepare_plan_pages",
                return_value=PreprocessingResult(pages, ()),
            ),
            patch("estimating_tool.interactive_app.LocalModelAdapter") as adapter,
        ):
            worker.run()

        adapter.assert_not_called()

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
                confidence="Manual",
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
            confidence="Uncalibrated",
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
                confidence="Manual",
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
            confidence="Manual",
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
                confidence="Manual",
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
        source.write_bytes(b"not an image")

        with patch(
            "estimating_tool.interactive_app.QFileDialog.getOpenFileNames",
            return_value=([str(source)], ""),
        ):
            self.window.add_files_button.click()
        plans = self.window.store.list_plans(project_id)
        self.assertEqual(len(plans), 1)
        with patch.object(self.window, "_show_warning"):
            self.window.process_plans_button.click()
            deadline = time.monotonic() + 10
            while self.window._analysis_thread is not None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
        self.assertIsNone(self.window._analysis_thread)
        self.assertIn("failed", self.window.processing_status.text().lower())

        self.window.plan_list.setCurrentRow(0)
        self.window.remove_plan_button.click()
        self.assertEqual(self.window.store.list_plans(project_id), [])


if __name__ == "__main__":
    unittest.main()
