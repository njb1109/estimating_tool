"""Interactive PySide6 application shell for local residential estimates."""

from __future__ import annotations

import csv
import html
import json
import sqlite3
import threading
from pathlib import Path
from typing import Mapping, Sequence, TypedDict

from PySide6.QtCore import QObject, QSettings, Qt, QThread, QUrl, Signal, QStandardPaths
from PySide6.QtGui import QColor, QDesktopServices, QMouseEvent, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from estimating_tool.estimates import EstimateResult, build_estimate
from estimating_tool.model_adapter import (
    DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS,
    LocalModelAdapter,
    LocalModelTimeoutError,
    LocalModelUnavailableError,
    ModelOutputValidationError,
    PreparedPageUnavailableError,
)
from estimating_tool.observations import CandidateObservation
from estimating_tool.plan_preprocessing import (
    PageFailure,
    PreparedPage,
    prepare_plan_pages,
)
from estimating_tool.project_store import ProjectStore
from estimating_tool.qwen_runtime import Qwen3VLRuntime


_MEASUREMENT_FIELDS = (
    "Slab length",
    "Slab width",
    "Slab thickness",
    "Wall length",
    "Stud spacing",
    "Footprint length",
    "Footprint width",
    "Wall height",
    "Sheet width",
    "Sheet length",
    "Roof overhang",
    "Roof pitch",
)
_UNIT_OPTIONS = ("ft", "in", "in on center", "pitch", "pieces", "sheets", "")
_SUPPORTED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg"}
_ESTIMATE_EXPORT_FIELDS = (
    ("group", "Group"),
    ("item", "Item"),
    ("base_quantity", "Base quantity"),
    ("waste_factor", "Waste"),
    ("final_quantity", "Final quantity"),
    ("unit", "Unit"),
    ("source_page", "Source page"),
    ("assumptions", "Assumptions / formula"),
    ("review_status", "Review status"),
)


class _PlanProcessingResult(TypedDict):
    pages: tuple[PreparedPage, ...]
    candidates: tuple[tuple[CandidateObservation, Path], ...]
    failures: tuple[PageFailure, ...]
    error: str
    cancelled: bool
    selection_cancelled: bool


class SectionHeader(QFrame):
    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("screenTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("supportingText")
        layout.addWidget(title_label)
        layout.addWidget(subtitle_label)


class MainScreen(QWidget):
    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__()
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(32, 28, 32, 28)
        self.content_layout.setSpacing(18)
        self.content_layout.addWidget(SectionHeader(title, subtitle))


class MeasurementDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        plans: Sequence[Mapping[str, object]],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Enter Measurement")
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name = QComboBox()
        self.name.setEditable(True)
        self.name.addItems(_MEASUREMENT_FIELDS)
        self.name.currentTextChanged.connect(self._suggest_unit)

        self.value = QLineEdit()
        self.value.setPlaceholderText("Enter a confirmed value")

        self.unit = QComboBox()
        self.unit.addItems(_UNIT_OPTIONS)

        self.source = QComboBox()
        self.source.addItem("Manual entry", None)
        for plan in plans:
            path = str(plan["path"])
            self.source.addItem(Path(path).name, path)

        self.page = QSpinBox()
        self.page.setRange(0, 100000)
        self.page.setSpecialValueText("Manual")
        self.page.setToolTip("Use 0 when the value is not taken from a plan page.")
        self.source.currentIndexChanged.connect(self._source_changed)

        self.evidence = QLineEdit()
        self.evidence.setPlaceholderText("Plan callout or estimator note")

        form.addRow("Measurement", self.name)
        form.addRow("Value", self.value)
        form.addRow("Unit", self.unit)
        form.addRow("Source file", self.source)
        form.addRow("Source page", self.page)
        form.addRow("Evidence / note", self.evidence)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._suggest_unit(self.name.currentText())

    def _suggest_unit(self, name: str) -> None:
        normalized = name.strip().lower()
        if "thickness" in normalized:
            unit = "in"
        elif "spacing" in normalized:
            unit = "in on center"
        elif "pitch" in normalized:
            unit = "pitch"
        elif normalized:
            unit = "ft"
        else:
            unit = ""
        index = self.unit.findText(unit)
        if index >= 0:
            self.unit.setCurrentIndex(index)

    def _source_changed(self, index: int) -> None:
        self.page.setValue(1 if self.source.itemData(index) else 0)


class PageSelectionListWidget(QListWidget):
    def __init__(self) -> None:
        super().__init__()
        self._pressed_row: int | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        item = self.itemAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and item is not None:
            self._pressed_row = self.row(item)
            event.accept()
            return
        self._pressed_row = None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pressed_row = self._pressed_row
        self._pressed_row = None
        if event.button() == Qt.MouseButton.LeftButton and pressed_row is not None:
            item = self.itemAt(event.position().toPoint())
            if item is not None and self.row(item) == pressed_row:
                item.setCheckState(
                    Qt.CheckState.Unchecked
                    if item.checkState() == Qt.CheckState.Checked
                    else Qt.CheckState.Checked
                )
            event.accept()
            return
        super().mouseReleaseEvent(event)


class PageSelectionDialog(QDialog):
    def __init__(self, parent: QWidget, pages: Sequence[PreparedPage]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select Plan Pages")
        self.resize(620, 420)

        layout = QVBoxLayout(self)
        instructions = QLabel(
            "Click one or more pages to select them. Click a selected page again "
            "to remove it. Choose Analyze Selected Pages to begin; unselected "
            "pages will be skipped."
        )
        instructions.setWordWrap(True)
        layout.addWidget(instructions)

        self.page_list = PageSelectionListWidget()
        self._page_items: list[tuple[QListWidgetItem, PreparedPage]] = []
        for page in pages:
            item = QListWidgetItem(
                f"{page.source_path.name} — Page {page.source_page}"
            )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.page_list.addItem(item)
            self._page_items.append((item, page))
        self.page_list.itemChanged.connect(self._update_accept_button)
        layout.addWidget(self.page_list)

        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        self._accept_button = self.button_box.button(
            QDialogButtonBox.StandardButton.Ok
        )
        if self._accept_button is None:
            raise RuntimeError("The page-selection dialog has no accept button.")
        self._accept_button.setText("Analyze Selected Pages")
        self._accept_button.setEnabled(False)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

    def selected_pages(self) -> tuple[PreparedPage, ...]:
        return tuple(
            page
            for item, page in self._page_items
            if item.checkState() == Qt.CheckState.Checked
        )

    def _update_accept_button(self, _: QListWidgetItem) -> None:
        self._accept_button.setEnabled(bool(self.selected_pages()))


class AnalysisWorker(QObject):
    progress = Signal(int, str)
    pages_prepared = Signal(object)
    completed = Signal(object)

    def __init__(
        self,
        sources: Sequence[Path],
        prepared_dir: Path,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self.sources = tuple(sources)
        self.prepared_dir = prepared_dir
        self.cancel_event = cancel_event
        self._page_selection_ready = threading.Event()
        self._selected_pages: tuple[PreparedPage, ...] = ()

    def set_selected_pages(self, pages: Sequence[PreparedPage]) -> None:
        self._selected_pages = tuple(pages)
        self._page_selection_ready.set()

    def run(self) -> None:
        try:
            prepared = prepare_plan_pages(self.sources, self.prepared_dir)
        except OSError as error:
            self.completed.emit(
                {
                    "pages": (),
                    "candidates": (),
                    "failures": (),
                    "error": f"Could not prepare local plan pages: {error}",
                    "cancelled": False,
                    "selection_cancelled": False,
                }
            )
            return
        failures = list(prepared.failures)
        if self.cancel_event.is_set():
            self.completed.emit(
                {
                    "pages": prepared.pages,
                    "candidates": (),
                    "failures": tuple(failures),
                    "error": "",
                    "cancelled": True,
                    "selection_cancelled": False,
                }
            )
            return
        if not prepared.pages:
            self.completed.emit(
                {
                    "pages": (),
                    "candidates": (),
                    "failures": tuple(failures),
                    "error": "No readable plan pages were found.",
                    "cancelled": False,
                    "selection_cancelled": False,
                }
            )
            return

        self.pages_prepared.emit(prepared.pages)
        while not self._page_selection_ready.wait(0.1):
            if self.cancel_event.is_set():
                break
        if self.cancel_event.is_set():
            self.completed.emit(
                {
                    "pages": prepared.pages,
                    "candidates": (),
                    "failures": tuple(failures),
                    "error": "",
                    "cancelled": True,
                    "selection_cancelled": False,
                }
            )
            return
        selected_pages = tuple(
            page for page in self._selected_pages if page in prepared.pages
        )
        if not selected_pages:
            self.completed.emit(
                {
                    "pages": prepared.pages,
                    "candidates": (),
                    "failures": tuple(failures),
                    "error": "",
                    "cancelled": True,
                    "selection_cancelled": True,
                }
            )
            return

        try:
            adapter = LocalModelAdapter(
                Qwen3VLRuntime(),
                timeout_seconds=DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS,
            )
        except LocalModelUnavailableError as error:
            self.completed.emit(
                {
                    "pages": prepared.pages,
                    "candidates": (),
                    "failures": tuple(failures),
                    "error": str(error),
                    "cancelled": False,
                    "selection_cancelled": False,
                }
            )
            return

        candidates: list[tuple[CandidateObservation, Path]] = []
        cancelled = False
        page_count = len(selected_pages)
        for index, page in enumerate(selected_pages):
            if self.cancel_event.is_set():
                cancelled = True
                break
            try:
                candidates.extend(
                    (candidate, page.source_path)
                    for candidate in adapter.analyze_page(page)
                )
            except (
                LocalModelTimeoutError,
                ModelOutputValidationError,
                PreparedPageUnavailableError,
                OSError,
                RuntimeError,
                ValueError,
            ) as error:
                failures.append(
                    PageFailure(
                        page.source_path,
                        page.source_page,
                        str(error),
                    )
                )
            self.progress.emit(
                int((index + 1) * 100 / page_count),
                "Analyzing plan pages locally",
            )

        self.completed.emit(
            {
                "pages": selected_pages,
                "candidates": tuple(candidates),
                "failures": tuple(failures),
                "error": "",
                "cancelled": cancelled or self.cancel_event.is_set(),
                "selection_cancelled": False,
            }
        )


class EstimatorMainWindow(QMainWindow):
    def __init__(self, data_dir: Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Residential Estimator")
        self.resize(1180, 760)
        self.settings = QSettings("CCE270", "ResidentialEstimator")
        self.store = ProjectStore(data_dir or self._default_data_dir())
        self.current_project_id: str | None = None
        self._updating_review = False
        self._estimate_stale = True
        self._estimate_result = EstimateResult((), None, False)
        self._calculated_project_ids: set[str] = set()
        self._analysis_thread: QThread | None = None
        self._analysis_worker: AnalysisWorker | None = None
        self._cancel_event: threading.Event | None = None
        self._build_interface()
        self._connect_actions()
        theme = self.settings.value("theme", "light")
        self.apply_theme(theme if isinstance(theme, str) else "light")
        self.refresh_recent_projects()

    @staticmethod
    def _default_data_dir() -> Path:
        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation
        )
        return Path(location) if location else Path.home() / ".residential_estimator"

    def _build_interface(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(210)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(16, 20, 16, 18)
        sidebar_layout.setSpacing(8)

        project_title = QLabel("Residential Estimator")
        project_title.setObjectName("appTitle")
        sidebar_layout.addWidget(project_title)
        sidebar_layout.addSpacing(18)

        self.nav_buttons = QButtonGroup(self)
        self.nav_buttons.setExclusive(True)
        self.pages = QStackedWidget()
        self._build_project_page()
        self._build_upload_page()
        self._build_review_page()
        self._build_estimate_page()
        for index, (label, page) in enumerate(
            (
                ("Project", self.project_page),
                ("Upload", self.upload_page),
                ("Review", self.review_page),
                ("Estimate", self.estimate_page),
            )
        ):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName("navButton")
            button.setChecked(index == 0)
            self.nav_buttons.addButton(button, index)
            sidebar_layout.addWidget(button)
            self.pages.addWidget(page)

        sidebar_layout.addStretch()
        self.status_label = QLabel("No project open")
        self.status_label.setObjectName("statusText")
        sidebar_layout.addWidget(self.status_label)
        self.theme_button = QPushButton("Switch to Dark Theme")
        self.theme_button.setObjectName("themeButton")
        sidebar_layout.addWidget(self.theme_button)

        root_layout.addWidget(self.sidebar)
        root_layout.addWidget(self.pages)

    def _build_project_page(self) -> None:
        self.project_page = MainScreen(
            "Projects", "Create or open a local residential estimate."
        )
        actions = QFrame()
        actions.setObjectName("flatSection")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(20, 18, 20, 18)
        actions_layout.setSpacing(12)
        self.create_project_button = QPushButton("Create New Project")
        self.create_project_button.setObjectName("primaryButton")
        self.open_project_button = QPushButton("Open Project")
        self.open_project_button.setEnabled(False)
        self.delete_project_button = QPushButton("Delete Selected Project")
        self.delete_project_button.setEnabled(False)
        self.delete_project_button.setToolTip(
            "Delete the selected project after confirmation."
        )
        actions_layout.addWidget(self.create_project_button)
        actions_layout.addWidget(self.open_project_button)
        actions_layout.addWidget(self.delete_project_button)
        actions_layout.addStretch()
        self.project_page.content_layout.addWidget(actions)
        self.project_page.content_layout.addWidget(QLabel("Recent projects"))
        self.recent_projects = QTableWidget(0, 3)
        self.recent_projects.setHorizontalHeaderLabels(["Project", "Updated", "Status"])
        self.recent_projects.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.recent_projects.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.recent_projects.setObjectName("dataTable")
        self.project_page.content_layout.addWidget(self.recent_projects)

    def _build_upload_page(self) -> None:
        self.upload_page = MainScreen(
            "Plan Upload", "Import plans and prepare pages for local processing."
        )
        self.add_files_button = QPushButton("Add PDF or PNG/JPEG Files")
        self.add_files_button.setObjectName("primaryButton")
        self.upload_page.content_layout.addWidget(self.add_files_button)

        file_row = QFrame()
        file_row.setObjectName("flatSection")
        file_layout = QVBoxLayout(file_row)
        file_layout.setContentsMargins(18, 16, 18, 16)
        file_layout.addWidget(QLabel("Selected plans"))
        self.plan_list = QListWidget()
        self.plan_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        file_layout.addWidget(self.plan_list)
        plan_actions = QHBoxLayout()
        self.remove_plan_button = QPushButton("Remove Selected")
        self.move_plan_up_button = QPushButton("Move Up")
        self.move_plan_down_button = QPushButton("Move Down")
        plan_actions.addWidget(self.remove_plan_button)
        plan_actions.addWidget(self.move_plan_up_button)
        plan_actions.addWidget(self.move_plan_down_button)
        plan_actions.addStretch()
        file_layout.addLayout(plan_actions)
        self.upload_page.content_layout.addWidget(file_row)

        processing_actions = QHBoxLayout()
        self.process_plans_button = QPushButton("Process Plans Locally")
        self.process_plans_button.setObjectName("primaryButton")
        self.cancel_processing_button = QPushButton("Cancel Processing")
        self.cancel_processing_button.setEnabled(False)
        processing_actions.addWidget(self.process_plans_button)
        processing_actions.addWidget(self.cancel_processing_button)
        self.upload_page.content_layout.addLayout(processing_actions)
        self.processing_status = QLabel("Ready to process")
        self.processing_progress = QProgressBar()
        self.processing_progress.setRange(0, 100)
        self.processing_progress.setValue(0)
        self.upload_page.content_layout.addWidget(self.processing_status)
        self.upload_page.content_layout.addWidget(self.processing_progress)
        self.upload_page.content_layout.addStretch()

    def _build_review_page(self) -> None:
        self.review_page = MainScreen(
            "Measurement Review", "Review candidates and confirm inputs before estimating."
        )
        controls = QHBoxLayout()
        self.add_measurement_button = QPushButton("Enter Measurement")
        self.confirm_measurement_button = QPushButton("Confirm Selected")
        self.exclude_measurement_button = QPushButton("Exclude Selected")
        self.recalculate_button = QPushButton("Calculate")
        self.recalculate_button.setObjectName("primaryButton")
        for button in (
            self.add_measurement_button,
            self.confirm_measurement_button,
            self.exclude_measurement_button,
        ):
            controls.addWidget(button)
        controls.addStretch()
        controls.addWidget(self.recalculate_button)
        self.review_page.content_layout.addLayout(controls)

        self.review_table = QTableWidget(0, 7)
        self.review_table.setHorizontalHeaderLabels(
            [
                "Measurement",
                "Value",
                "Unit",
                "Source Page",
                "Confidence / Evidence",
                "Status",
                "Model",
            ]
        )
        self.review_table.setObjectName("dataTable")
        self.review_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.review_table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.configure_table_sizing(self.review_table)
        self.review_page.content_layout.addWidget(self.review_table)

        self.open_source_button = QPushButton("Open Source Plan in External Viewer")
        self.review_page.content_layout.addWidget(self.open_source_button)
        self.review_details = QLabel("Select a measurement to view its evidence and formula inputs.")
        self.review_details.setWordWrap(True)
        self.review_details.setObjectName("supportingText")
        self.review_page.content_layout.addWidget(self.review_details)

    def _build_estimate_page(self) -> None:
        self.estimate_page = MainScreen(
            "Estimate", "Review calculated quantities, assumptions, and export actions."
        )
        summary = QFrame()
        summary.setObjectName("estimateSummary")
        summary_layout = QGridLayout(summary)
        summary_layout.setContentsMargins(18, 14, 18, 14)
        summary_layout.addWidget(QLabel("Home area"), 0, 0)
        self.home_area_value = QLabel("Not available")
        summary_layout.addWidget(self.home_area_value, 1, 0)
        summary_layout.addWidget(QLabel("Concrete"), 0, 1)
        self.concrete_value = QLabel("Not calculated")
        summary_layout.addWidget(self.concrete_value, 1, 1)
        summary_layout.addWidget(QLabel("Review status"), 0, 2)
        self.estimate_status_value = QLabel("Needs recalculation")
        summary_layout.addWidget(self.estimate_status_value, 1, 2)
        self.estimate_page.content_layout.addWidget(summary)

        self.estimate_progress = QProgressBar()
        self.estimate_progress.setObjectName("estimateProgress")
        self.estimate_progress.setAccessibleName("Estimate recalculation progress")
        self.estimate_progress.setRange(0, 100)
        self.estimate_progress.setValue(0)
        self.estimate_progress.setFormat("Needs recalculation")
        self.estimate_page.content_layout.addWidget(self.estimate_progress)

        self.estimate_empty_state = QLabel(
            "No estimate results yet. Confirm supported measurements, then recalculate."
        )
        self.estimate_empty_state.setObjectName("supportingText")
        self.estimate_empty_state.setWordWrap(True)
        self.estimate_page.content_layout.addWidget(self.estimate_empty_state)

        self.estimate_table = QTableWidget(0, 9)
        self.estimate_table.setHorizontalHeaderLabels(
            [
                "Group",
                "Item",
                "Base quantity",
                "Waste",
                "Final quantity",
                "Unit",
                "Source page",
                "Assumptions / formula",
                "Review status",
            ]
        )
        self.estimate_table.setObjectName("dataTable")
        self.estimate_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.configure_table_sizing(self.estimate_table)
        self.estimate_page.content_layout.addWidget(self.estimate_table)

        export_actions = QHBoxLayout()
        export_actions.addStretch()
        self.export_pdf_button = QPushButton("Export PDF")
        self.export_csv_button = QPushButton("Export CSV")
        self.finalize_button = QPushButton("Finalize Estimate")
        self.finalize_button.setToolTip(
            "Available after recalculation when all estimate items are complete or excluded."
        )
        self.export_pdf_button.setToolTip(
            "Available after the estimate is finalized."
        )
        self.export_csv_button.setToolTip(
            "Available after the estimate is finalized."
        )
        self.finalize_button.setObjectName("primaryButton")
        self.export_pdf_button.setEnabled(False)
        self.export_csv_button.setEnabled(False)
        self.finalize_button.setEnabled(False)
        export_actions.addWidget(self.export_pdf_button)
        export_actions.addWidget(self.export_csv_button)
        export_actions.addWidget(self.finalize_button)
        self.estimate_page.content_layout.addLayout(export_actions)
        self.estimate_action_hint = QLabel(
            "Recalculate after editing. Resolve or exclude incomplete items, then finalize to enable exports."
        )
        self.estimate_action_hint.setObjectName("supportingText")
        self.estimate_action_hint.setWordWrap(True)
        self.estimate_page.content_layout.addWidget(self.estimate_action_hint)

    def _connect_actions(self) -> None:
        self.nav_buttons.idClicked.connect(self.pages.setCurrentIndex)
        self.pages.currentChanged.connect(self._sync_sidebar_navigation)
        self.theme_button.clicked.connect(self.toggle_theme)
        self.create_project_button.clicked.connect(self.create_project)
        self.open_project_button.clicked.connect(self.open_selected_project)
        self.delete_project_button.clicked.connect(self.delete_selected_project)
        self.recent_projects.itemSelectionChanged.connect(
            self._project_selection_changed
        )
        self.add_files_button.clicked.connect(self.add_plan_files)
        self.remove_plan_button.clicked.connect(self.remove_selected_plans)
        self.move_plan_up_button.clicked.connect(lambda: self.move_selected_plan(-1))
        self.move_plan_down_button.clicked.connect(lambda: self.move_selected_plan(1))
        self.process_plans_button.clicked.connect(self.start_processing)
        self.cancel_processing_button.clicked.connect(self.cancel_processing)
        self.add_measurement_button.clicked.connect(self.enter_measurement)
        self.confirm_measurement_button.clicked.connect(self.confirm_selected_measurements)
        self.exclude_measurement_button.clicked.connect(self.exclude_selected_measurements)
        self.recalculate_button.clicked.connect(self.recalculate)
        self.open_source_button.clicked.connect(self.open_source_plan)
        self.review_table.itemChanged.connect(self._review_item_changed)
        self.review_table.itemSelectionChanged.connect(self._show_review_details)
        self.estimate_table.cellDoubleClicked.connect(self._show_estimate_details)
        self.finalize_button.clicked.connect(self.finalize_estimate)
        self.export_csv_button.clicked.connect(self.export_csv)
        self.export_pdf_button.clicked.connect(self.export_pdf)

    def _sync_sidebar_navigation(self, page_index: int) -> None:
        button = self.nav_buttons.button(page_index)
        if button is not None:
            button.setChecked(True)

    def configure_table_sizing(self, table: QTableWidget) -> None:
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        table.setWordWrap(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setResizeContentsPrecision(-1)
        header.setMinimumHeight(34)
        table.resizeColumnsToContents()

    def create_project(self) -> None:
        name, accepted = QInputDialog.getText(self, "Create Project", "Project name:")
        if not accepted:
            return
        if not name.strip():
            self._show_error("Project name is required.")
            return
        try:
            project = self.store.create_project(name)
            if self._load_project(str(project["id"])):
                self.pages.setCurrentIndex(1)
        except (OSError, sqlite3.Error) as error:
            self._show_error(f"Could not create project: {error}")

    def _project_selection_changed(self) -> None:
        selected = bool(self.recent_projects.selectionModel().selectedRows())
        can_open_or_delete = selected and self._analysis_thread is None
        self.open_project_button.setEnabled(can_open_or_delete)
        self.delete_project_button.setEnabled(can_open_or_delete)
        effect = self.open_project_button.graphicsEffect()
        if can_open_or_delete and effect is None:
            glow = QGraphicsDropShadowEffect(self.open_project_button)
            glow.setBlurRadius(22)
            glow.setColor(QColor(37, 99, 235, 190))
            glow.setOffset(0, 0)
            self.open_project_button.setGraphicsEffect(glow)
        elif not can_open_or_delete and effect is not None:
            self.open_project_button.setGraphicsEffect(None)

    def open_selected_project(self) -> None:
        selected_rows = self.recent_projects.selectionModel().selectedRows()
        if not selected_rows:
            return
        name_item = self.recent_projects.item(selected_rows[0].row(), 0)
        if name_item is None:
            self._show_error("The selected project is no longer available.")
            return
        project_id = name_item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(project_id, str) or not project_id:
            self._show_error("The selected project has an invalid identifier.")
            return
        if self._load_project(project_id):
            self.recent_projects.clearSelection()
            self.pages.setCurrentWidget(self.upload_page)

    def _load_project(self, project_id: str) -> bool:
        try:
            project = self.store.get_project(project_id)
            self.current_project_id = project_id
            self.settings.setValue("last_project_id", project_id)
            self._refresh_plan_list()
            self._refresh_review_table()
            self._render_saved_estimate(project)
            self._update_project_status()
            self.refresh_recent_projects()
            return True
        except (OSError, sqlite3.Error, KeyError) as error:
            self._show_error(f"Could not open project: {error}")
            return False

    def delete_selected_project(self) -> None:
        selected_rows = self.recent_projects.selectionModel().selectedRows()
        if not selected_rows:
            return
        name_item = self.recent_projects.item(selected_rows[0].row(), 0)
        if name_item is None:
            self._show_error("The selected project is no longer available.")
            return
        project_id = name_item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(project_id, str) or not project_id:
            self._show_error("The selected project has an invalid identifier.")
            return
        try:
            project = self.store.get_project(project_id)
        except (sqlite3.Error, KeyError) as error:
            self._show_error(f"Could not load the selected project: {error}")
            return
        answer = QMessageBox.question(
            self,
            "Delete Project",
            f"Delete '{project['name']}' and its local project data and plan files?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.delete_project(project_id)
            if self.current_project_id == project_id:
                self._reset_current_project_state()
                self.pages.setCurrentWidget(self.project_page)
            self.refresh_recent_projects()
            self._project_selection_changed()
        except (OSError, sqlite3.Error, ValueError) as error:
            self._show_error(f"Could not delete project: {error}")

    def _reset_current_project_state(self) -> None:
        self.current_project_id = None
        self.plan_list.clear()
        self.review_table.setRowCount(0)
        self.review_details.setText(
            "Select a measurement to view its evidence and formula inputs."
        )
        self.estimate_table.setRowCount(0)
        self._estimate_stale = True
        self._estimate_result = EstimateResult((), None, False)
        self.estimate_empty_state.setText(
            "No estimate results yet. Confirm supported measurements, then recalculate."
        )
        self.estimate_empty_state.setVisible(True)
        self.home_area_value.setText("Not available")
        self.concrete_value.setText("Not calculated")
        self.estimate_status_value.setText("No project open")
        self._set_recalculation_progress(0, "Needs recalculation")
        self.finalize_button.setEnabled(False)
        self.export_csv_button.setEnabled(False)
        self.export_pdf_button.setEnabled(False)
        self._update_calculate_button_label()
        self._update_estimate_action_hint()
        self._update_project_status()

    def refresh_recent_projects(self) -> None:
        projects = self.store.list_projects()
        self.recent_projects.setRowCount(len(projects))
        for row, project in enumerate(projects):
            name_item = QTableWidgetItem(str(project["name"]))
            name_item.setData(Qt.ItemDataRole.UserRole, project["id"])
            values = (
                name_item,
                QTableWidgetItem(str(project["updated_at"])),
                QTableWidgetItem("Finalized" if project["finalized"] else "Draft"),
            )
            for column, item in enumerate(values):
                self.recent_projects.setItem(row, column, item)
        self.recent_projects.resizeColumnsToContents()

    def _require_project(self) -> str | None:
        if self.current_project_id is None:
            self._show_info("Create or open a project first.")
            return None
        return self.current_project_id

    def _refresh_plan_list(self) -> None:
        self.plan_list.clear()
        if self.current_project_id is None:
            self.remove_plan_button.setEnabled(False)
            self.move_plan_up_button.setEnabled(False)
            self.move_plan_down_button.setEnabled(False)
            return
        for plan in self.store.list_plans(self.current_project_id):
            path = str(plan["path"])
            item = QListWidgetItem(Path(path).name)
            item.setData(Qt.ItemDataRole.UserRole, plan["id"])
            item.setData(Qt.ItemDataRole.UserRole + 1, path)
            self.plan_list.addItem(item)
        has_plans = self.plan_list.count() > 0
        self.remove_plan_button.setEnabled(has_plans)
        self.move_plan_up_button.setEnabled(has_plans)
        self.move_plan_down_button.setEnabled(has_plans)

    def add_plan_files(self) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        sources, _ = QFileDialog.getOpenFileNames(
            self,
            "Add Plan Files",
            "",
            "Plan files (*.pdf *.png *.jpg *.jpeg)",
        )
        failures: list[str] = []
        for source_text in sources:
            source = Path(source_text)
            if source.suffix.lower() not in _SUPPORTED_SUFFIXES:
                failures.append(f"{source.name}: unsupported file type")
                continue
            try:
                self.store.add_plan(project_id, source)
            except (OSError, sqlite3.Error, KeyError) as error:
                failures.append(f"{source.name}: {error}")
        self._refresh_plan_list()
        self._invalidate_estimate()
        self.refresh_recent_projects()
        if failures:
            self._show_error("Some files could not be added:\n" + "\n".join(failures))

    def remove_selected_plans(self) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        selected = self.plan_list.selectedItems()
        if not selected:
            self._show_info("Select one or more plan files to remove.")
            return
        failures = []
        removed = False
        for item in selected:
            try:
                self.store.remove_plan(
                    project_id, str(item.data(Qt.ItemDataRole.UserRole))
                )
                removed = True
            except (OSError, sqlite3.Error, ValueError) as error:
                failures.append(f"{item.text()}: {error}")
        self._refresh_plan_list()
        if removed:
            self._invalidate_estimate()
        if failures:
            self._show_error("Some plan files could not be removed:\n" + "\n".join(failures))

    def move_selected_plan(self, offset: int) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        row = self.plan_list.currentRow()
        destination = row + offset
        if row < 0 or not 0 <= destination < self.plan_list.count():
            return
        try:
            plans = self.store.list_plans(project_id)
            plan_ids = [str(plan["id"]) for plan in plans]
            plan_ids[row], plan_ids[destination] = plan_ids[destination], plan_ids[row]
            self.store.reorder_plans(project_id, plan_ids)
            self._refresh_plan_list()
            self.plan_list.setCurrentRow(destination)
        except sqlite3.Error as error:
            self._show_error(f"Could not reorder plan files: {error}")

    def start_processing(self) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        if self._analysis_thread is not None:
            return
        plans = self.store.list_plans(project_id)
        if not plans:
            self._show_info("Add a PDF, PNG, or JPEG plan before processing.")
            return

        self._cancel_event = threading.Event()
        thread = QThread(self)
        worker = AnalysisWorker(
            [Path(str(plan["path"])) for plan in plans],
            self.store.prepared_pages_dir(project_id),
            self._cancel_event,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._update_processing_progress)
        worker.pages_prepared.connect(self._select_pages_for_processing)
        worker.completed.connect(self._finish_processing)
        worker.completed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._analysis_finished)
        self._analysis_thread = thread
        self._analysis_worker = worker
        for button in (
            self.create_project_button,
            self.open_project_button,
            self.delete_project_button,
            self.add_files_button,
            self.remove_plan_button,
            self.move_plan_up_button,
            self.move_plan_down_button,
            self.process_plans_button,
        ):
            button.setEnabled(False)
        self.cancel_processing_button.setEnabled(True)
        self.processing_progress.setValue(0)
        self.processing_status.setText("Preparing plan pages for your selection")
        thread.start()

    def _select_pages_for_processing(
        self,
        pages: tuple[PreparedPage, ...],
    ) -> None:
        worker = self._analysis_worker
        if worker is None:
            if self._cancel_event is not None:
                self._cancel_event.set()
            self._show_error("Page selection is unavailable; processing was cancelled.")
            return

        dialog = PageSelectionDialog(self, pages)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected_pages = dialog.selected_pages()
            if selected_pages:
                self.processing_progress.setValue(0)
                self.processing_status.setText(
                    f"Analyzing {len(selected_pages)} selected plan pages locally"
                )
            worker.set_selected_pages(selected_pages)
        else:
            worker.set_selected_pages(())

    def _update_processing_progress(self, progress: int, status: str) -> None:
        self.processing_progress.setValue(progress)
        self.processing_status.setText(status)

    def cancel_processing(self) -> None:
        if self._cancel_event is None:
            return
        self._cancel_event.set()
        self.cancel_processing_button.setEnabled(False)
        self.processing_status.setText(
            "Cancellation requested; waiting for the current page operation."
        )

    def _finish_processing(self, result: _PlanProcessingResult) -> None:
        project_id = self.current_project_id
        if project_id is None:
            return
        candidates = result["candidates"]
        saved_candidates = False
        save_error: str | None = None
        for candidate, source_path in candidates:
            if not isinstance(candidate, CandidateObservation):
                continue
            unit = candidate.unit.value if candidate.unit is not None else ""
            try:
                self.store.add_measurement(
                    project_id,
                    name=candidate.observation_type.value.replace("_", " ").title(),
                    value=str(candidate.value),
                    unit=unit,
                    source_page=candidate.source_page,
                    source_path=str(source_path),
                    evidence=candidate.evidence_note,
                    confidence=f"{candidate.confidence:.0%} (uncalibrated)",
                    status="Needs confirmation",
                    model_version=candidate.model_version,
                )
                saved_candidates = True
            except (OSError, sqlite3.Error, KeyError) as error:
                save_error = str(error)
                self.processing_status.setText(
                    "Processing finished, but some results could not be saved."
                )
                break

        failures = result["failures"]
        messages = [
            f"{failure.source_path.name}"
            + (f", page {failure.source_page}" if failure.source_page else "")
            + f": {failure.message}"
            for failure in failures
        ]
        if result["cancelled"]:
            self.processing_progress.setValue(0)
            if result["selection_cancelled"]:
                self.processing_status.setText(
                    "Page selection cancelled. No plan pages were analyzed."
                )
            else:
                self.processing_status.setText(
                    "Processing cancelled. Existing project data was preserved."
                )
        elif result["error"]:
            self.processing_progress.setValue(100)
            self.processing_status.setText(
                "Plan processing failed. Manual measurement entry remains available."
            )
            self._show_warning(
                "Plan processing failed",
                f"{result['error']}\n\nYou can continue with manual measurement entry.",
            )
        elif messages:
            self.processing_progress.setValue(100)
            self.processing_status.setText("Processing completed with page errors")
            self._show_warning("Plan processing issues", "\n".join(messages))
        else:
            self.processing_progress.setValue(100)
            self.processing_status.setText(
                f"Processing complete. {len(candidates)} candidate observations need review."
            )
        if save_error:
            self.processing_progress.setValue(100)
            self.processing_status.setText(
                "Processing finished, but some observations were not saved."
            )
            self._show_error(f"Could not save a plan observation: {save_error}")
        if saved_candidates:
            self._refresh_review_table()
            self._invalidate_estimate()
        self.refresh_recent_projects()

    def _analysis_finished(self) -> None:
        self._analysis_thread = None
        self._analysis_worker = None
        self._cancel_event = None
        for button in (
            self.create_project_button,
            self.add_files_button,
        ):
            button.setEnabled(True)
        self._project_selection_changed()
        try:
            has_plans = bool(
                self.current_project_id
                and self.store.list_plans(self.current_project_id)
            )
        except sqlite3.Error as error:
            has_plans = False
            self._show_error(f"Could not refresh the plan list: {error}")
        self.remove_plan_button.setEnabled(has_plans)
        self.move_plan_up_button.setEnabled(has_plans)
        self.move_plan_down_button.setEnabled(has_plans)
        self.process_plans_button.setEnabled(self.current_project_id is not None)
        self.cancel_processing_button.setEnabled(False)

    def enter_measurement(self) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        dialog = MeasurementDialog(self, self.store.list_plans(project_id))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = dialog.name.currentText().strip()
        value = dialog.value.text().strip()
        if not name or not value:
            self._show_error("Enter both a measurement name and value.")
            return
        source_path = dialog.source.currentData()
        page = dialog.page.value() or None
        evidence = dialog.evidence.text().strip() or "Entered by estimator."
        try:
            self.store.add_measurement(
                project_id,
                name=name,
                value=value,
                unit=dialog.unit.currentText(),
                source_page=page,
                source_path=str(source_path) if source_path else None,
                evidence=evidence,
                confidence="Manual",
                status="Confirmed",
            )
            self._refresh_review_table()
            self._invalidate_estimate()
            self.refresh_recent_projects()
        except (sqlite3.Error, OSError) as error:
            self._show_error(f"Could not save measurement: {error}")

    def _refresh_review_table(self) -> None:
        if self.current_project_id is None:
            self.review_table.setRowCount(0)
            return
        measurements = self.store.list_measurements(self.current_project_id)
        self._updating_review = True
        self.review_table.setRowCount(len(measurements))
        for row, measurement in enumerate(measurements):
            source_page = (
                f"Page {measurement['source_page']}"
                if measurement["source_page"]
                else "Manual"
            )
            if measurement["source_path"]:
                source_page += f" · {Path(str(measurement['source_path'])).name}"
            values = (
                str(measurement["name"]),
                str(measurement["value"]),
                str(measurement["unit"]),
                source_page,
                f"{measurement['confidence']} — {measurement['evidence']}",
                str(measurement["status"]),
                str(measurement["model_version"] or "Manual"),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, measurement["id"])
                if column not in (0, 1, 2):
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.review_table.setItem(row, column, item)
        self._updating_review = False
        self.configure_table_sizing(self.review_table)

    def _review_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_review or item.column() not in (0, 1, 2):
            return
        name_item = self.review_table.item(item.row(), 0)
        value_item = self.review_table.item(item.row(), 1)
        unit_item = self.review_table.item(item.row(), 2)
        status_item = self.review_table.item(item.row(), 5)
        if (
            name_item is None
            or value_item is None
            or unit_item is None
            or status_item is None
        ):
            return
        measurement_id = str(name_item.data(Qt.ItemDataRole.UserRole))
        self._updating_review = True
        status_item.setText("Needs confirmation")
        self._updating_review = False
        try:
            self.store.update_measurement(
                measurement_id,
                name=name_item.text().strip(),
                value=value_item.text().strip(),
                unit=unit_item.text().strip(),
                status="Needs confirmation",
            )
            self._invalidate_estimate()
            self.refresh_recent_projects()
        except (sqlite3.Error, KeyError) as error:
            self._show_error(f"Could not save measurement edit: {error}")

    def _selected_measurement_rows(self) -> list[int]:
        return sorted({index.row() for index in self.review_table.selectionModel().selectedRows()})

    def confirm_selected_measurements(self) -> None:
        if self._require_project() is None:
            return
        rows = self._selected_measurement_rows()
        if not rows:
            self._show_info("Select one or more measurements to confirm.")
            return
        try:
            for row in rows:
                name_item = self.review_table.item(row, 0)
                value_item = self.review_table.item(row, 1)
                unit_item = self.review_table.item(row, 2)
                status_item = self.review_table.item(row, 5)
                if (
                    name_item is None
                    or value_item is None
                    or unit_item is None
                    or status_item is None
                ):
                    continue
                if not name_item.text().strip() or not value_item.text().strip():
                    self._show_error(
                        "A measurement must have a name and value before confirmation."
                    )
                    return
                measurement_id = str(name_item.data(Qt.ItemDataRole.UserRole))
                self.store.update_measurement(measurement_id, status="Confirmed")
                self._updating_review = True
                status_item.setText("Confirmed")
                self._updating_review = False
            self._invalidate_estimate()
            self.pages.setCurrentWidget(self.estimate_page)
            self._recalculate(show_empty_notice=False)
        except (sqlite3.Error, KeyError) as error:
            self._refresh_review_table()
            self._show_error(f"Could not confirm the selected measurements: {error}")

    def exclude_selected_measurements(self) -> None:
        if self._require_project() is None:
            return
        rows = self._selected_measurement_rows()
        if not rows:
            self._show_info("Select one or more measurements to exclude.")
            return
        try:
            for row in rows:
                name_item = self.review_table.item(row, 0)
                status_item = self.review_table.item(row, 5)
                if name_item is None or status_item is None:
                    continue
                self.store.update_measurement(
                    str(name_item.data(Qt.ItemDataRole.UserRole)), status="Excluded"
                )
                self._updating_review = True
                status_item.setText("Excluded")
                self._updating_review = False
            self._invalidate_estimate()
            self.refresh_recent_projects()
        except (sqlite3.Error, KeyError) as error:
            self._refresh_review_table()
            self._show_error(f"Could not exclude the selected measurements: {error}")

    def _show_review_details(self) -> None:
        rows = self._selected_measurement_rows()
        if not rows:
            self.review_details.setText(
                "Select a measurement to view its evidence and formula inputs."
            )
            return
        row = rows[0]
        evidence = self.review_table.item(row, 4)
        label = self.review_table.item(row, 0)
        value = self.review_table.item(row, 1)
        unit = self.review_table.item(row, 2)
        source = self.review_table.item(row, 3)
        if (
            evidence is None
            or label is None
            or value is None
            or unit is None
            or source is None
        ):
            self.review_details.setText(
                "The selected measurement details are unavailable."
            )
            return
        self.review_details.setText(
            f"{label.text()}: {value.text()} {unit.text()} — "
            f"{source.text()}. {evidence.text()}"
        )

    def recalculate(self) -> None:
        self.pages.setCurrentWidget(self.estimate_page)
        self._recalculate(show_empty_notice=True)

    def _recalculate(self, *, show_empty_notice: bool) -> bool:
        project_id = self._require_project()
        if project_id is None:
            return False
        self._set_recalculation_progress(10, "Loading confirmed measurements")
        try:
            measurements = self.store.list_measurements(project_id)
            self._set_recalculation_progress(45, "Calculating quantities")
            result = build_estimate(measurements)
            self._set_recalculation_progress(85, "Saving estimate")
            self.store.save_estimate(project_id, result.as_records())
            self._calculated_project_ids.add(project_id)
            self._update_calculate_button_label()
            self._estimate_result = result
            self._estimate_stale = False
            self._render_estimate(result)
            if not result.lines:
                self.estimate_status_value.setText("No calculable measurements")
                if show_empty_notice:
                    self._show_info(
                        "No supported estimate inputs are available yet. Enter or confirm the required measurements."
                    )
            self.refresh_recent_projects()
            self._set_recalculation_progress(100, "Recalculation complete")
            return True
        except (sqlite3.Error, ValueError) as error:
            self._set_recalculation_progress(0, "Recalculation failed")
            self._show_error(f"Could not recalculate the estimate: {error}")
            return False

    def _set_recalculation_progress(self, value: int, status: str) -> None:
        self.estimate_progress.setValue(value)
        self.estimate_progress.setFormat(status)
        self.estimate_progress.repaint()

    def _render_saved_estimate(self, project: Mapping[str, object]) -> None:
        try:
            records = json.loads(str(project.get("estimate_json", "[]")))
        except json.JSONDecodeError as error:
            self._show_error(f"Saved estimate data is invalid: {error}")
            records = []
        if not isinstance(records, list) or any(
            not isinstance(record, dict) for record in records
        ):
            self._show_error("Saved estimate data has an unexpected format.")
            records = []
        if records and self.current_project_id is not None:
            self._calculated_project_ids.add(self.current_project_id)
        self._update_calculate_button_label()
        self._estimate_stale = not bool(records)
        measurements = (
            self.store.list_measurements(self.current_project_id)
            if self.current_project_id is not None
            else []
        )
        self._estimate_result = build_estimate(measurements)
        self._fill_estimate_table(records)
        self.estimate_empty_state.setVisible(not records)
        if not records:
            self.estimate_empty_state.setText(
                "No saved estimate yet. Confirm supported measurements, then recalculate."
            )
        self._update_estimate_summary(self._estimate_result)
        finalized = bool(project.get("finalized")) and not self._estimate_stale
        self.export_csv_button.setEnabled(finalized)
        self.export_pdf_button.setEnabled(finalized)
        self.finalize_button.setEnabled(
            not finalized and self._estimate_result.can_finalize and not self._estimate_stale
        )
        self._update_estimate_action_hint(finalized=finalized)
        self._set_recalculation_progress(
            100 if not self._estimate_stale else 0,
            "Saved estimate loaded" if not self._estimate_stale else "Needs recalculation",
        )

    def _render_estimate(self, result: EstimateResult) -> None:
        records = result.as_records()
        self._fill_estimate_table(records)
        self.estimate_empty_state.setVisible(not records)
        if not records:
            self.estimate_empty_state.setText(
                "Calculation completed, but no supported estimate outputs were found. "
                "Review measurement names, values, units, and confirmation status, then recalculate."
            )
        self._update_estimate_summary(result)
        ready = result.can_finalize and not self._estimate_stale
        self.finalize_button.setEnabled(ready)
        self.export_csv_button.setEnabled(False)
        self.export_pdf_button.setEnabled(False)
        self.estimate_status_value.setText(
            "Ready to finalize" if ready else "Needs estimator input"
        )
        self._update_estimate_action_hint()

    def _fill_estimate_table(self, records: Sequence[Mapping[str, object]]) -> None:
        self.estimate_table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = (
                str(record.get("group", "")),
                str(record.get("item", "")),
                str(record.get("base_quantity", "")),
                str(record.get("waste_factor", "")),
                str(record.get("final_quantity", "")),
                str(record.get("unit", "")),
                str(record.get("source_page", "")),
                str(record.get("assumptions", "")),
                str(record.get("review_status", "")),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.estimate_table.setItem(row, column, item)
        self.configure_table_sizing(self.estimate_table)

    def _update_estimate_summary(self, result: EstimateResult) -> None:
        if result.home_area is None:
            self.home_area_value.setText("Not available")
        else:
            area = f"{result.home_area:.2f}".rstrip("0").rstrip(".")
            self.home_area_value.setText(f"{area} ft²")
        concrete = next(
            (line.final_quantity for line in result.lines if line.group == "Concrete"),
            "Not calculated",
        )
        self.concrete_value.setText(concrete)
        self.estimate_status_value.setText(
            "Ready to finalize" if result.can_finalize else "Needs estimator input"
        )

    def _invalidate_estimate(self) -> None:
        if self.current_project_id is None:
            return
        self._estimate_stale = True
        self._estimate_result = EstimateResult((), None, False)
        self.store.save_estimate(self.current_project_id, [], False)
        self.estimate_table.setRowCount(0)
        self.estimate_empty_state.setText(
            "Inputs changed. Recalculate to refresh estimate results."
        )
        self.estimate_empty_state.setVisible(True)
        self.home_area_value.setText("Not available")
        self.concrete_value.setText("Not calculated")
        self.estimate_status_value.setText("Recalculate after input changes")
        self._set_recalculation_progress(0, "Needs recalculation")
        self.finalize_button.setEnabled(False)
        self.export_csv_button.setEnabled(False)
        self.export_pdf_button.setEnabled(False)
        self._update_estimate_action_hint()
        self._update_project_status()

    def _update_estimate_action_hint(self, *, finalized: bool = False) -> None:
        if self.current_project_id is None:
            message = "Open or create a project before estimating or exporting."
        elif finalized:
            message = "Estimate finalized. PDF and CSV exports are available."
        elif self._estimate_stale:
            message = (
                "Recalculate after input changes. Resolve or exclude incomplete items "
                "before finalizing."
            )
        elif not self._estimate_result.lines:
            message = (
                "Enter supported confirmed measurements and recalculate to create estimate "
                "items. Finalize the estimate before exporting."
            )
        elif self._estimate_result.can_finalize:
            message = "Finalize the complete estimate to enable PDF and CSV exports."
        else:
            message = (
                "Resolve or explicitly exclude incomplete items shown in the table before "
                "finalizing. PDF and CSV exports require a finalized estimate."
            )
        self.estimate_action_hint.setText(message)

    def _update_calculate_button_label(self) -> None:
        has_calculated = self.current_project_id in self._calculated_project_ids
        self.recalculate_button.setText(
            "Recalculate" if has_calculated else "Calculate"
        )

    def finalize_estimate(self) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        if self._estimate_stale:
            self._show_warning(
                "Recalculation required",
                "Recalculate the estimate after the latest input changes before finalizing.",
            )
            return
        result = build_estimate(self.store.list_measurements(project_id))
        if not result.can_finalize:
            self._show_warning(
                "Estimate is incomplete",
                "Resolve or explicitly exclude every required input before finalizing.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Finalize Estimate",
            "Finalize this estimate? Its quantities will be available for export.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.save_estimate(project_id, result.as_records(), True)
        except sqlite3.Error as error:
            self._show_error(f"Could not finalize the estimate: {error}")
            return
        self._estimate_result = result
        self._estimate_stale = False
        self.export_csv_button.setEnabled(True)
        self.export_pdf_button.setEnabled(True)
        self.finalize_button.setEnabled(False)
        self.estimate_status_value.setText("Finalized")
        self._update_estimate_action_hint(finalized=True)
        self._update_project_status()
        self.refresh_recent_projects()

    def _finalized_records(self) -> list[dict[str, object]] | None:
        project_id = self._require_project()
        if project_id is None:
            return None
        try:
            project = self.store.get_project(project_id)
            if not project["finalized"]:
                self._show_info("Finalize the estimate before exporting.")
                return None
            records = json.loads(str(project["estimate_json"]))
            if not isinstance(records, list) or any(
                not isinstance(record, dict) for record in records
            ):
                raise ValueError("Saved estimate data is not a list.")
            return records
        except (sqlite3.Error, KeyError, json.JSONDecodeError, ValueError) as error:
            self._show_error(f"Could not load the finalized estimate: {error}")
            return None

    def export_csv(self) -> None:
        records = self._finalized_records()
        if records is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Estimate CSV", "estimate.csv", "CSV files (*.csv)"
        )
        if not path:
            return
        try:
            with Path(path).open("w", newline="", encoding="utf-8-sig") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[field for field, _ in _ESTIMATE_EXPORT_FIELDS],
                )
                writer.writeheader()
                writer.writerows(records)
            self._show_info(f"CSV export saved to:\n{path}")
        except (OSError, csv.Error) as error:
            self._show_error(f"Could not export CSV: {error}")

    def export_pdf(self) -> None:
        records = self._finalized_records()
        if records is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Estimate PDF", "estimate.pdf", "PDF files (*.pdf)"
        )
        if not path:
            return
        escaped_rows = "".join(
            "<tr>"
            + "".join(
                f"<td>{html.escape(str(record.get(field, '')))}</td>"
                for field, _ in _ESTIMATE_EXPORT_FIELDS
            )
            + "</tr>"
            for record in records
        )
        html_headers = "".join(
            f"<th>{html.escape(label)}</th>"
            for _, label in _ESTIMATE_EXPORT_FIELDS
        )
        document = QTextDocument()
        document.setHtml(
            "<html><head><style>"
            "body{font-family:Arial,sans-serif;font-size:9pt}"
            "table{border-collapse:collapse;width:100%}"
            "th,td{border:1px solid #888;padding:4px;text-align:left}"
            "th{background:#e8eef8}"
            "</style></head><body><h1>Residential Material Estimate</h1>"
            f"<table><thead><tr>{html_headers}</tr></thead>"
            f"<tbody>{escaped_rows}</tbody></table></body></html>"
        )
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        try:
            document.print_(printer)
            self._show_info(f"PDF export saved to:\n{path}")
        except (OSError, RuntimeError) as error:
            self._show_error(f"Could not export PDF: {error}")

    def _show_estimate_details(self, row: int, _: int) -> None:
        assumptions = self.estimate_table.item(row, 7)
        if assumptions is not None:
            QMessageBox.information(self, "Calculation Details", assumptions.text())

    def open_source_plan(self) -> None:
        project_id = self._require_project()
        if project_id is None:
            return
        source_path: str | None = None
        source_page: str | None = None
        rows = self._selected_measurement_rows()
        if rows:
            id_item = self.review_table.item(rows[0], 0)
            if id_item is not None:
                measurement_id = str(id_item.data(Qt.ItemDataRole.UserRole))
                measurement = next(
                    (
                        record
                        for record in self.store.list_measurements(project_id)
                        if record["id"] == measurement_id
                    ),
                    None,
                )
                if measurement is not None:
                    path_value = measurement["source_path"]
                    if isinstance(path_value, str):
                        source_path = path_value
                    source_page = str(measurement["source_page"] or "")
        if not source_path:
            selected = self.plan_list.currentItem()
            if selected is not None:
                selected_path = selected.data(Qt.ItemDataRole.UserRole + 1)
                if isinstance(selected_path, str):
                    source_path = selected_path
        if not source_path or not Path(source_path).is_file():
            self._show_info("Select a measurement or source plan file first.")
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(source_path))
        if not opened:
            self._show_error(f"Could not open the source plan: {source_path}")
            return
        detail = f" Verify page {source_page} in the viewer." if source_page else ""
        self.review_details.setText(f"Opened the source plan.{detail}")

    def _update_project_status(self) -> None:
        if self.current_project_id is None:
            self.status_label.setText("No project open")
            return
        project = self.store.get_project(self.current_project_id)
        state = "Finalized" if project["finalized"] else "Draft"
        self.status_label.setText(f"Project: {project['name']} · {state}")

    def toggle_theme(self) -> None:
        current = self.settings.value("theme", "light")
        self.apply_theme("dark" if current == "light" else "light")

    def apply_theme(self, theme: str) -> None:
        theme = "dark" if theme == "dark" else "light"
        self.settings.setValue("theme", theme)
        self.theme_button.setText(
            "Switch to Light Theme" if theme == "dark" else "Switch to Dark Theme"
        )
        application = QApplication.instance()
        if not isinstance(application, QApplication):
            raise RuntimeError("The Qt application is not initialized.")
        application.setStyleSheet(self.theme_stylesheet(theme))

    def theme_stylesheet(self, theme: str) -> str:
        if theme == "dark":
            colors = (
                "#151b23", "#1d2530", "#e6edf3", "#9da9b7",
                "#2f81f7", "#26374d", "#303946", "#58a6ff", "#252d38",
            )
        else:
            colors = (
                "#f4f7fa", "#ffffff", "#1d2633", "#667085",
                "#2563eb", "#e8eef8", "#dde4ec", "#1d4ed8", "#e8eef3",
            )
        (
            window, surface, text, muted, primary, selected,
            divider, focus, disabled_surface,
        ) = colors
        return f"""
            QMainWindow, QWidget {{
                background: {window};
                color: {text};
                font-family: "Segoe UI";
                font-size: 13px;
            }}
            QLabel#screenTitle {{ font-size: 24px; font-weight: 600; }}
            QLabel#supportingText, QLabel#statusText {{ color: {muted}; }}
            QLabel#appTitle {{ font-size: 15px; font-weight: 600; padding-bottom: 6px; }}
            QFrame#sidebar {{ background: {surface}; border-right: 1px solid {divider}; }}
            QPushButton {{
                border: 1px solid {divider}; border-radius: 4px; padding: 9px 14px;
                background: {surface}; color: {text}; text-align: left;
            }}
            QPushButton:hover {{ border-color: {focus}; }}
            QPushButton#navButton {{ border: none; padding: 10px 12px; background: transparent; }}
            QPushButton#navButton:checked {{
                background: {selected}; color: {focus}; font-weight: 600;
            }}
            QPushButton#themeButton {{ text-align: center; }}
            QPushButton#primaryButton {{
                background: {primary}; border-color: {primary}; color: #ffffff;
                font-weight: 600; text-align: center;
            }}
            QPushButton#primaryButton:hover {{
                border: 2px solid {focus};
            }}
            QPushButton:disabled, QPushButton#primaryButton:disabled {{
                background: {disabled_surface}; border-color: {divider}; color: {muted};
            }}
            QFrame#flatSection {{
                background: {surface}; border: 1px solid {divider}; border-radius: 4px;
            }}
            QFrame#estimateSummary {{
                background: {surface}; border-left: 4px solid {primary};
                border-top: 1px solid {divider}; border-right: 1px solid {divider};
                border-bottom: 1px solid {divider};
            }}
            QTableWidget {{
                background: {surface}; alternate-background-color: {window};
                gridline-color: {divider}; border: 1px solid {divider};
            }}
            QHeaderView::section {{
                background: {surface}; color: {text}; border: none;
                border-bottom: 1px solid {divider}; padding: 8px; font-weight: 600;
            }}
            QLineEdit, QComboBox, QSpinBox {{
                background: {surface}; border: 1px solid {divider};
                border-radius: 4px; padding: 8px;
            }}
            QProgressBar {{
                border: 1px solid {divider}; border-radius: 4px;
                text-align: center; min-height: 18px;
            }}
            QProgressBar::chunk {{ background: {primary}; }}
        """

    @staticmethod
    def _show_error(message: str) -> None:
        QMessageBox.critical(None, "Residential Estimator", message)

    @staticmethod
    def _show_warning(title: str, message: str) -> None:
        QMessageBox.warning(None, title, message)

    @staticmethod
    def _show_info(message: str) -> None:
        QMessageBox.information(None, "Residential Estimator", message)
