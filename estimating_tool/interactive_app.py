import csv
import html
import math
import sqlite3
import sys
from pathlib import Path

from threading import Event

from PySide6.QtCore import QMarginsF, Qt, QSettings, QThread, Signal
from PySide6.QtGui import (
    QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
    QHBoxLayout, QHeaderView, QLabel, QCheckBox, QLineEdit, QMainWindow, QProgressBar,
    QListWidget, QListWidgetItem, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QFileDialog, QMessageBox, QFormLayout,
    QScrollArea,
)

from estimating_tool.estimates import (
    DIMENSION_DEFINITIONS,
    ESTIMATE_REQUIREMENTS,
    ESTIMATE_TYPES,
    ROOF_PITCH_OPTIONS,
    canonicalize_dimensions,
    calculate_selected_estimates,
    missing_estimate_dimensions,
    normalize_dimension_value,
    suggest_dimension_key,
)
from estimating_tool.plan_analysis import (
    DEFAULT_MODEL,
    PlanAnalysisError,
    prepare_plan_page,
    request_copilot_candidates,
)
from estimating_tool.plan_metadata import format_file_size, get_plan_page_count
from estimating_tool.project_store import ProjectStore


PRIMARY = "#2768A8"
PRIMARY_HOVER = "#4A90D9"
LEGACY_DEFAULT_MODEL = "gpt-5.4"


def _configured_copilot_model(settings):
    model = str(settings.value("copilot_model", DEFAULT_MODEL) or DEFAULT_MODEL).strip()
    if model == LEGACY_DEFAULT_MODEL:
        model = DEFAULT_MODEL
        settings.setValue("copilot_model", model)
    return model or DEFAULT_MODEL


class CopilotConsentDialog(QDialog):
    def __init__(self, source_references, model, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Send plan pages to GitHub Copilot?")
        self.resize(560, 390)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Only the prepared pages listed below will be sent to GitHub Copilot "
            f"using model {model}. No other project files or pages will be sent."
        ))
        layout.addWidget(QLabel(
            "Review the complete list before choosing to send:"
        ))

        self.page_list = QLabel("\n".join(source_references))
        self.page_list.setObjectName("copilotConsentPageList")
        self.page_list.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self.page_list.setWordWrap(True)

        self.page_scroll_area = QScrollArea()
        self.page_scroll_area.setObjectName("copilotConsentPageScrollArea")
        self.page_scroll_area.setWidgetResizable(True)
        self.page_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.page_scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.page_scroll_area.setWidget(self.page_list)
        self.page_scroll_area.setFixedHeight(220)
        layout.addWidget(self.page_scroll_area)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes
            | QDialogButtonBox.StandardButton.No
        )
        buttons.button(QDialogButtonBox.StandardButton.Yes).setText(
            "Send selected pages"
        )
        buttons.button(QDialogButtonBox.StandardButton.No).setText("Cancel")
        buttons.button(QDialogButtonBox.StandardButton.No).setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AnalysisWorker(QThread):
    completed = Signal(int, object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, project_id, pages, model):
        super().__init__()
        self.project_id = project_id
        self.pages = pages
        self.model = model
        self.cancel_requested = Event()

    def cancel(self):
        self.cancel_requested.set()

    def run(self):
        if self.cancel_requested.is_set():
            self.cancelled.emit()
            return
        try:
            result = request_copilot_candidates(self.pages, self.model)
        except PlanAnalysisError as error:
            if self.cancel_requested.is_set():
                self.cancelled.emit()
            else:
                self.failed.emit(str(error))
            return
        if self.cancel_requested.is_set():
            self.cancelled.emit()
            return
        self.completed.emit(self.project_id, result)


class FloorAssignmentDialog(QDialog):
    FLOOR_CHOICES = (
        "Building-wide",
        "Basement",
        "Ground floor",
        "First floor",
        "Second floor",
        "Third floor",
        "Fourth floor",
        "Roof / building-wide",
    )

    def __init__(self, pages, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review floor assignments")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "AI floor labels are suggestions only. Confirm a floor for every page; "
            "use Building-wide for details that are not tied to one floor."
        ))
        self.table = QTableWidget(len(pages), 3)
        self.table.setHorizontalHeaderLabels(
            ["Plan page", "AI suggestion and evidence", "Confirmed floor"]
        )
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.pages = pages
        self.floor_fields = []
        for row, page in enumerate(pages):
            self.table.setItem(row, 0, QTableWidgetItem(page["source_page"]))
            suggestion = page["suggested_floor"]
            if page["uncertainty_status"] == "uncertain":
                suggestion += " (uncertain)"
            if page["evidence"]:
                suggestion += f"\n{page['evidence']}"
            self.table.setItem(row, 1, QTableWidgetItem(suggestion))
            field = QComboBox()
            field.setEditable(True)
            field.addItem("Select floor", "")
            for floor in self.FLOOR_CHOICES:
                field.addItem(floor, floor)
            selected = page["confirmed_floor"] or page["suggested_floor"]
            if selected:
                field.setCurrentText(selected)
            self.table.setCellWidget(row, 2, field)
            self.floor_fields.append(field)
        layout.addWidget(self.table)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def assignments(self):
        return [
            {
                "source_plan_id": page["source_plan_id"],
                "page_number": page["page_number"],
                "confirmed_floor": (
                    ""
                    if field.currentText().strip() == "Select floor"
                    else field.currentText().strip()
                ),
            }
            for page, field in zip(self.pages, self.floor_fields)
        ]

    def _accept_if_valid(self):
        if any(not item["confirmed_floor"] for item in self.assignments()):
            QMessageBox.warning(
                self,
                "Floor assignment required",
                "Confirm a floor label for every page.",
            )
            return
        self.accept()


class MeasurementReviewDialog(QDialog):
    def __init__(self, measurement=None, parent=None, requires_verification=False):
        super().__init__(parent)
        self.setWindowTitle(
            "Review measurement" if measurement else "Add confirmed measurement"
        )
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.dimension_combo = QComboBox()
        self.dimension_combo.addItem("Choose a calculation dimension", "")
        for key, (label, unit) in DIMENSION_DEFINITIONS.items():
            self.dimension_combo.addItem(f"{label} ({unit})", key)
        form.addRow("Use this measurement as:", self.dimension_combo)

        self.name_edit = QLineEdit()
        self.value_edit = QLineEdit()
        self.value_edit.setPlaceholderText("Decimal or fraction")
        self.unit_edit = QLineEdit()
        self.source_edit = QLineEdit()
        self.evidence_edit = QLineEdit()
        self.evidence_is_required = (
            requires_verification
            or (
                measurement is not None
                and measurement.get("source_page") != "Manual input"
                and bool(measurement.get("evidence"))
            )
        )
        self._autofilled_name = None
        self._autofilled_unit = None
        form.addRow("Measurement name:", self.name_edit)
        form.addRow("Value:", self.value_edit)
        form.addRow("Unit (use the unit shown for the dimension):", self.unit_edit)
        form.addRow("Source page:", self.source_edit)
        if self.evidence_is_required:
            form.addRow("Evidence:", self.evidence_edit)
        layout.addLayout(form)
        layout.addWidget(QLabel(
            "Only confirmed dimensions are used in estimates. Values are converted "
            "to the selected dimension's unit."
        ))
        self.verification = None
        if requires_verification:
            self.verification = QCheckBox(
                "I checked this value against the source plan and confirm it."
            )
            layout.addWidget(self.verification)
        self.dimension_combo.currentIndexChanged.connect(self._fill_dimension_hint)
        if measurement:
            self.name_edit.setText(measurement["name"])
            self.value_edit.setText(str(measurement["value"]))
            self.unit_edit.setText(measurement["unit"])
            self.source_edit.setText(measurement["source_page"])
            self.evidence_edit.setText(measurement["evidence"])
            dimension_key = (
                measurement.get("dimension_key")
                or suggest_dimension_key(measurement["name"])
            )
            index = self.dimension_combo.findData(dimension_key)
            self.dimension_combo.setCurrentIndex(index)
        else:
            self.source_edit.clear()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _fill_dimension_hint(self):
        key = self.dimension_combo.currentData()
        if not key:
            return
        name, unit = DIMENSION_DEFINITIONS[key]
        current_name = self.name_edit.text().strip()
        if not current_name or current_name == self._autofilled_name:
            self.name_edit.setText(name)
            self._autofilled_name = name
        else:
            self._autofilled_name = None
        current_unit = self.unit_edit.text().strip()
        if not current_unit or current_unit == self._autofilled_unit:
            self.unit_edit.setText(unit)
            self._autofilled_unit = unit
        else:
            self._autofilled_unit = None

    def measurement(self):
        if self.verification is not None and not self.verification.isChecked():
            raise ValueError(
                "Review the source plan and confirm the candidate before using it."
            )
        dimension_key = self.dimension_combo.currentData()
        if not dimension_key:
            raise ValueError("Choose what calculation dimension this value represents.")
        name = self.name_edit.text().strip()
        source_page = self.source_edit.text().strip()
        evidence = self.evidence_edit.text().strip()
        if (
            not name or not source_page
            or (self.evidence_is_required and not evidence)
        ):
            if self.evidence_is_required:
                raise ValueError(
                    "Measurement name, source page, and evidence are required."
                )
            raise ValueError("Measurement name and source page are required.")
        value, unit = normalize_dimension_value(
            self.value_edit.text(), self.unit_edit.text(), dimension_key
        )
        if value == 0 and dimension_key not in {"roof_overhang_ft", "pitch_rise_in"}:
            raise ValueError(
                f"{DIMENSION_DEFINITIONS[dimension_key][0]} must be greater than zero."
            )
        return {
            "dimension_key": dimension_key,
            "name": name,
            "value": value,
            "unit": unit,
            "source_page": source_page,
            "evidence": evidence if self.evidence_is_required else "",
        }

    def _accept_if_valid(self):
        try:
            self.measurement()
        except ValueError as error:
            QMessageBox.warning(self, "Invalid measurement", str(error))
            return
        self.accept()


class EstimateInputDialog(QDialog):
    def __init__(
        self,
        measurements,
        parent=None,
        available_types=None,
        preselected_types=(),
        fixed_selection=False,
        context_label="",
    ):
        super().__init__(parent)
        self.setWindowTitle(
            f"Choose estimate types — {context_label}"
            if context_label else "Choose estimate types"
        )
        self.confirmed_measurements = canonicalize_dimensions(measurements)
        self.manual_values = {}
        self.checkboxes = {}
        self.available_types = tuple(available_types or ESTIMATE_TYPES)
        preselected_types = set(preselected_types)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            f"Select the estimate types you need{' for ' + context_label if context_label else ''}. "
            "Confirmed plan dimensions are reused; enter any missing values below."
        ))
        for estimate_type in self.available_types:
            missing = missing_estimate_dimensions(estimate_type, measurements)
            label = f"{estimate_type} — ready" if not missing else (
                f"{estimate_type} — missing: {', '.join(missing)}"
            )
            checkbox = QCheckBox(label)
            checkbox.toggled.connect(self._update_missing_dimensions)
            self.checkboxes[estimate_type] = checkbox
            layout.addWidget(checkbox)

        self.missing_summary = QLabel("Select estimate types to see missing dimensions.")
        layout.addWidget(self.missing_summary)
        self.missing_panel = QWidget()
        self.missing_form = QFormLayout(self.missing_panel)
        layout.addWidget(self.missing_panel)
        self.missing_fields = {}
        for estimate_type in preselected_types:
            checkbox = self.checkboxes.get(estimate_type)
            if checkbox is not None:
                checkbox.setChecked(True)
                checkbox.setEnabled(not fixed_selection)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.accept_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_types(self):
        return [
            estimate_type for estimate_type, checkbox in self.checkboxes.items()
            if checkbox.isChecked()
        ]

    def _update_missing_dimensions(self):
        for key, field in self.missing_fields.items():
            if isinstance(field, QComboBox):
                current_data = field.currentData()
                self.manual_values[key] = (
                    "" if current_data is None else float(current_data)
                )
            else:
                self.manual_values[key] = field.text()
        while self.missing_form.rowCount():
            self.missing_form.removeRow(0)

        selected_types = self.selected_types()
        missing_keys = []
        for estimate_type in selected_types:
            for key in ESTIMATE_REQUIREMENTS[estimate_type]:
                if (
                    estimate_type == "Wall framing"
                    and key == "footprint_length_ft"
                    and "footprint_width_ft" in self.confirmed_measurements
                ):
                    continue
                if (
                    key not in self.confirmed_measurements
                    and key not in missing_keys
                ):
                    missing_keys.append(key)

        self.missing_fields = {}
        if not selected_types:
            self.missing_summary.setText(
                "Select estimate types to see missing dimensions."
            )
            return
        if not missing_keys:
            self.missing_summary.setText(
                "All required dimensions are confirmed in Review."
            )
            return

        self.missing_summary.setText(
            "These dimensions are not confirmed in the plans. Enter the values "
            "you want the estimate to use:"
        )
        for key in missing_keys:
            label, unit = DIMENSION_DEFINITIONS[key]
            if key == "framing_lumber_thickness_in":
                field = QComboBox()
                for size in (2,):
                    field.addItem(f"{size:g} in", size)
            elif key == "framing_lumber_width_in":
                field = QComboBox()
                for size in (4, 6, 8, 10, 12, 14, 16):
                    field.addItem(f"{size:g} in", size)
            elif key == "pitch_rise_in":
                field = QComboBox()
                field.addItem("Select roof pitch", None)
                for rise, degrees, multiplier in ROOF_PITCH_OPTIONS:
                    field.addItem(
                        f"{rise}/12 ({degrees:.1f}°) — {multiplier:.3f}",
                        rise,
                    )
                previous_value = self.manual_values.get(key)
                if previous_value != "":
                    previous_index = field.findData(previous_value)
                    if previous_index >= 0:
                        field.setCurrentIndex(previous_index)
            else:
                field = QLineEdit(self.manual_values.get(key, ""))
                field.setPlaceholderText("Enter value (decimal or fraction)")
            self.missing_fields[key] = field
            self.missing_form.addRow(f"{label} ({unit})", field)

    def manual_dimensions(self):
        dimensions = {}
        for key, field in self.missing_fields.items():
            label, unit = DIMENSION_DEFINITIONS[key]
            if isinstance(field, QComboBox):
                selected_value = field.currentData()
                if selected_value is None:
                    raise ValueError(f"Select {label.lower()}.")
                value = float(selected_value)
            else:
                text = field.text().strip()
                if not text:
                    raise ValueError(f"Enter {label.lower()} ({unit}).")
                value, _unit = normalize_dimension_value(text, unit, key)
            if value == 0 and key not in {
                "roof_overhang_ft", "pitch_rise_in",
            }:
                raise ValueError(f"{label} must be greater than zero.")
            dimensions[key] = value
        return dimensions

    def _accept_if_valid(self):
        selected_types = self.selected_types()
        if not selected_types:
            QMessageBox.warning(
                self, "No estimate types selected",
                "Select at least one estimate type.",
            )
            return
        try:
            dimensions = dict(self.confirmed_measurements)
            dimensions.update(self.manual_dimensions())
            calculate_selected_estimates(selected_types, dimensions)
        except ValueError as error:
            QMessageBox.warning(self, "Missing estimate dimensions", str(error))
            return
        self.accept()


class EstimatingApp(QMainWindow):
    def __init__(self, project_store=None):
        super().__init__()
        self.setWindowTitle("Residential Construction Estimator")
        self.resize(1180, 720)
        self.store = project_store or ProjectStore()
        self.settings = QSettings("CCE270", "EstimatingTool")
        self.current_project_id = None
        self.selected_project_id = None
        self.saved_estimate = False
        self.measurements_changed = False
        self.plan_files = []
        self.analysis_worker = None

        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(12, 18, 12, 18)
        side_layout.setSpacing(6)
        title = QLabel("Estimator")
        title.setObjectName("appTitle")
        side_layout.addWidget(title)

        self.nav_buttons = {}
        for name in ("Projects", "Upload", "Review", "Estimate"):
            button = QPushButton(name)
            button.setObjectName(f"nav{name}")
            button.setCheckable(True)
            button.setProperty("nav", True)
            button.clicked.connect(lambda checked=False, n=name: self.navigate(n))
            self.nav_buttons[name] = button
            side_layout.addWidget(button)

        side_layout.addStretch()
        self.theme_button = QPushButton("Dark theme")
        self.theme_button.setObjectName("themeSwitch")
        self.theme_button.setCheckable(True)
        self.theme_button.clicked.connect(self.toggle_theme)
        side_layout.addWidget(self.theme_button)
        root_layout.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("mainStack")
        self.projects_page = self._build_projects_page()
        self.upload_page = self._build_upload_page()
        self.review_page = self._build_review_page()
        self.estimate_page = self._build_estimate_page()
        for page in (self.projects_page, self.upload_page, self.review_page, self.estimate_page):
            self.stack.addWidget(page)
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.apply_theme(self.settings.value("theme", "light"))
        self.refresh_projects()
        self.navigate("Projects")

    def _page_title(self, title):
        label = QLabel(title)
        label.setObjectName("pageTitle")
        font = QFont(label.font())
        font.setPointSize(18)
        font.setBold(True)
        label.setFont(font)
        return label

    def _build_projects_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addWidget(self._page_title("Projects"))

        self.project_list = QTableWidget(0, 3)
        self.project_list.setObjectName("projectList")
        self.project_list.setHorizontalHeaderLabels(
            ["Project name", "Date created", "Date/time last updated"]
        )
        self.project_list.setShowGrid(True)
        self.project_list.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.project_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.project_list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.project_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.project_list.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.project_list.cellClicked.connect(self._select_project)
        layout.addWidget(self.project_list, 1)

        buttons = QHBoxLayout()
        self.create_project_button = QPushButton("Create Project")
        self.create_project_button.setObjectName("createProjectButton")
        self.open_project_button = QPushButton("Open Project")
        self.open_project_button.setObjectName("openProjectButton")
        self.delete_project_button = QPushButton("Delete Project")
        self.delete_project_button.setObjectName("deleteProjectButton")
        self.create_project_button.clicked.connect(self.create_project)
        self.open_project_button.clicked.connect(
            lambda _checked=False: self.open_project()
        )
        self.delete_project_button.clicked.connect(self.delete_project)
        buttons.addWidget(self.create_project_button)
        buttons.addWidget(self.open_project_button)
        buttons.addWidget(self.delete_project_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        return page

    def _build_upload_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 8, 24)
        layout.setSpacing(12)
        layout.addWidget(self._page_title("Upload plans"))

        self.upload_hint = QLabel("Choose a PDF or PNG/JPEG plan set for the active project.")
        self.upload_hint.setObjectName("uploadHint")
        layout.addWidget(self.upload_hint)

        self.plan_list = QTableWidget(0, 6)
        self.plan_list.setObjectName("planList")
        self.plan_list.setHorizontalHeaderLabels(
            ["Filename", "File type", "Page count", "File size", "Date added", "Notes"]
        )
        self.plan_list.setShowGrid(True)
        self.plan_list.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.plan_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.plan_list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.plan_list.setTextElideMode(Qt.ElideNone)
        self.plan_list.setWordWrap(True)
        self.plan_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.plan_list.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.plan_list.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.plan_list.cellClicked.connect(self._select_upload_row)
        self.plan_list.itemChanged.connect(self._select_upload_checkmark)
        layout.addWidget(self.plan_list, 1)

        notes_label = QLabel("Plan notes or clarifications")
        self.plan_notes = QLineEdit()
        self.plan_notes.setObjectName("planNotes")
        self.plan_notes.setPlaceholderText("Select an upload, enter a note, then press Enter.")
        self.plan_notes.returnPressed.connect(self.add_plan_note)
        self.manage_plan_notes_button = QPushButton("Manage Notes")
        self.manage_plan_notes_button.setObjectName("managePlanNotesButton")
        self.manage_plan_notes_button.clicked.connect(self.manage_plan_notes)
        layout.addWidget(notes_label)
        notes_row = QHBoxLayout()
        notes_row.addWidget(self.plan_notes, 1)
        notes_row.addWidget(self.manage_plan_notes_button)
        layout.addLayout(notes_row)

        row = QHBoxLayout()
        self.choose_files_button = QPushButton("Choose PDF or Images")
        self.choose_files_button.setObjectName("chooseFilesButton")
        self.process_button = QPushButton("Prepare Plans Locally")
        self.process_button.setObjectName("processPlansButton")
        self.analyze_button = QPushButton("Analyze Selected Pages")
        self.analyze_button.setObjectName("analyzePagesButton")
        self.review_floors_button = QPushButton("Review Floor Assignments")
        self.review_floors_button.setObjectName("reviewFloorsButton")
        self.copilot_settings_button = QPushButton("Copilot Settings")
        self.copilot_settings_button.setObjectName("copilotSettingsButton")
        self.choose_files_button.clicked.connect(self.choose_plan_files)
        self.process_button.clicked.connect(self.prepare_plans)
        self.analyze_button.clicked.connect(self.analyze_pages)
        self.review_floors_button.clicked.connect(self.review_floor_assignments)
        self.copilot_settings_button.clicked.connect(self.configure_copilot_settings)
        row.addWidget(self.choose_files_button)
        row.addWidget(self.process_button)
        row.addWidget(self.analyze_button)
        row.addWidget(self.review_floors_button)
        row.addWidget(self.copilot_settings_button)
        row.addStretch()
        layout.addLayout(row)

        self.process_status = QLabel("No active operation.")
        self.process_status.setObjectName("processStatus")
        self.progress = QProgressBar()
        self.progress.setObjectName("operationProgress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("cancelOperationButton")
        self.cancel_button.clicked.connect(self.cancel_operation)
        layout.addWidget(self.process_status)
        progress_row = QHBoxLayout()
        progress_row.addWidget(self.progress)
        progress_row.addWidget(self.cancel_button)
        layout.addLayout(progress_row)
        return page

    def _build_review_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(self._page_title("Review measurements"))

        hint = QLabel(
            "Confirm or add dimensions and assign each a calculation dimension. "
            "Only confirmed values are used to calculate estimates."
        )
        layout.addWidget(hint)

        self.review_table = QTableWidget(0, 7)
        self.review_table.setObjectName("reviewTable")
        headers = ["Measurement", "Value", "Unit", "Source page", "Evidence", "Status", "Action"]
        self.review_table.setHorizontalHeaderLabels(headers)
        self.review_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.review_table.horizontalHeader().setMinimumHeight(30)
        self.review_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.review_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.review_table.setTextElideMode(Qt.ElideNone)
        self.review_table.setWordWrap(False)
        layout.addWidget(self.review_table, 1)

        row = QHBoxLayout()
        self.add_measurement_button = QPushButton("Add Confirmed Measurement")
        self.open_plan_button = QPushButton("Open Source Plan")
        self.calculate_button = QPushButton("Calculate")
        self.calculate_button.setObjectName("calculateButton")
        self.add_measurement_button.clicked.connect(self.add_measurement)
        self.open_plan_button.clicked.connect(self.open_source_plan)
        self.calculate_button.clicked.connect(self.calculate)
        row.addWidget(self.add_measurement_button)
        row.addWidget(self.open_plan_button)
        row.addStretch()
        row.addWidget(self.calculate_button)
        layout.addLayout(row)
        return page

    def _build_estimate_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(self._page_title("Estimate"))

        self.estimate_summary = QLabel("No estimate calculated.")
        self.estimate_summary.setObjectName("estimateSummary")
        layout.addWidget(self.estimate_summary)

        self.estimate_table = QTableWidget(0, 9)
        self.estimate_table.setObjectName("estimateTable")
        headers = ["Group", "Item", "Base quantity", "Waste", "Final quantity", "Unit",
                   "Source page", "Assumptions", "Review status"]
        self.estimate_table.setHorizontalHeaderLabels(headers)
        self.estimate_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.estimate_table.horizontalHeader().setMinimumHeight(30)
        self.estimate_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.estimate_table.setWordWrap(False)
        layout.addWidget(self.estimate_table, 1)

        self.empty_state = QLabel("")
        self.empty_state.setObjectName("estimateEmptyState")
        layout.addWidget(self.empty_state)

        row = QHBoxLayout()
        self.export_pdf_button = QPushButton("Export PDF")
        self.export_csv_button = QPushButton("Export CSV")
        self.finalize_button = QPushButton("Finalize Estimate")
        self.export_hint = QLabel("Resolve every required input before finalizing or exporting.")
        self.export_hint.setObjectName("exportHint")
        self.export_pdf_button.clicked.connect(lambda: self.export_estimate("pdf"))
        self.export_csv_button.clicked.connect(lambda: self.export_estimate("csv"))
        self.finalize_button.clicked.connect(self.finalize_estimate)
        row.addWidget(self.export_pdf_button)
        row.addWidget(self.export_csv_button)
        row.addStretch()
        row.addWidget(self.finalize_button)
        layout.addWidget(self.export_hint)
        layout.addLayout(row)
        self.set_estimate_actions(False)
        return page

    def navigate(self, name):
        pages = {"Projects": 0, "Upload": 1, "Review": 2, "Estimate": 3}
        self.stack.setCurrentIndex(pages[name])
        for nav_name, button in self.nav_buttons.items():
            button.setChecked(nav_name == name)

    def refresh_projects(self):
        projects = self.store.list_projects()
        self.project_list.setRowCount(len(projects))
        for row, (project_id, name, created_at, updated_at) in enumerate(projects):
            values = [name, created_at[:10] if created_at else "", updated_at or ""]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, project_id)
                self.project_list.setItem(row, column, item)
        self.project_list.resizeColumnsToContents()

    def _select_project(self, row, _column):
        item = self.project_list.item(row, 0)
        self.selected_project_id = item.data(Qt.UserRole)
        self.open_project_button.setProperty("selected", True)
        self.open_project_button.style().unpolish(self.open_project_button)
        self.open_project_button.style().polish(self.open_project_button)

    def create_project(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Create Project")
        layout = QFormLayout(dialog)
        name = QLineEdit()
        layout.addRow("Project name:", name)
        buttons = QHBoxLayout()
        create = QPushButton("Create")
        cancel = QPushButton("Cancel")
        buttons.addWidget(create)
        buttons.addWidget(cancel)
        layout.addRow(buttons)
        create.clicked.connect(dialog.accept)
        cancel.clicked.connect(dialog.reject)
        if dialog.exec() == QDialog.Accepted and name.text().strip():
            project_id = self.store.create_project(name.text().strip())
            self.refresh_projects()
            self.open_project(project_id)

    def open_project(self, project_id=None):
        if project_id is not None:
            self.selected_project_id = project_id
        if self.selected_project_id is None:
            QMessageBox.information(self, "No project selected", "Select a project in the list first.")
            return
        self.current_project_id = self.selected_project_id
        self._load_saved_estimate()
        self.load_project_files()
        self.load_candidate_observations()
        self.navigate("Upload")

    def delete_project(self):
        if self.selected_project_id is None:
            QMessageBox.information(self, "No project selected", "Select a project in the list first.")
            return
        name = next(
            (project[1] for project in self.store.list_projects()
             if project[0] == self.selected_project_id),
            "",
        )
        answer = QMessageBox.question(
            self, "Delete project",
            f'Delete "{name}" and all of its local files and exports?',
        )
        if answer == QMessageBox.Yes:
            self.store.delete_project(self.selected_project_id)
            if self.current_project_id == self.selected_project_id:
                self.current_project_id = None
                self.plan_files = []
                self.plan_list.setRowCount(0)
                self.upload_hint.setText("Choose a project before uploading plans.")
                self.saved_estimate = False
                self.measurements_changed = False
                self.calculate_button.setText("Calculate")
                self.estimate_table.setRowCount(0)
                self.estimate_summary.setText("No estimate calculated.")
                self.empty_state.setText("")
                self.set_estimate_actions(False)
            self.selected_project_id = None
            self.refresh_projects()

    def load_project_files(self):
        signals_were_blocked = self.plan_list.blockSignals(True)
        try:
            self._populate_project_files()
        finally:
            self.plan_list.blockSignals(signals_were_blocked)

    def _populate_project_files(self):
        self.plan_list.setRowCount(0)
        self.plan_files = []
        if self.current_project_id is None:
            self.upload_hint.setText("Choose a project before uploading plans.")
            return
        self.upload_hint.setText("Plans are stored with the active project.")
        plans = self.store.list_plan_files(self.current_project_id)
        self.plan_list.setRowCount(len(plans))
        for row, plan in enumerate(plans):
            stored_path = plan["stored_path"]
            self.plan_files.append(stored_path)
            page_count = plan["page_count"]
            if page_count < 1:
                try:
                    page_count = get_plan_page_count(stored_path)
                except (OSError, ValueError):
                    page_count = None
                else:
                    try:
                        self.store.update_plan_page_count(
                            self.current_project_id, plan["id"], page_count
                        )
                    except sqlite3.Error as error:
                        QMessageBox.critical(
                            self, "Unable to save plan metadata", str(error)
                        )
            values = [
                plan["original_name"],
                plan["file_type"].lstrip(".").upper(),
                (
                    "Unreadable"
                    if page_count is None
                    else f"{page_count} page" + ("" if page_count == 1 else "s")
                ),
                format_file_size(plan["file_size_bytes"]),
                plan["added_at"],
                plan["notes"],
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, plan["id"])
                if column == 0:
                    item.setCheckState(Qt.Unchecked)
                    item.setData(Qt.UserRole + 1, stored_path)
                    item.setData(Qt.UserRole + 2, plan["original_name"])
                self.plan_list.setItem(row, column, item)
        self.plan_list.resizeColumnsToContents()
        self.plan_list.resizeRowsToContents()

    def _select_upload_row(self, row, _column):
        name = self.plan_list.item(row, 0).text()
        self.plan_notes.setPlaceholderText(f"Add a note for {name}, then press Enter.")

    def _select_upload_checkmark(self, item):
        if item.column() != 0:
            return
        self.plan_list.setCurrentCell(item.row(), 0)
        self.plan_list.selectRow(item.row())
        self._select_upload_row(item.row(), 0)

    def add_plan_note(self):
        note = self.plan_notes.text().strip()
        if not note:
            return
        row = self.plan_list.currentRow()
        if self.current_project_id is None or row < 0:
            QMessageBox.information(
                self, "Select an upload", "Select an upload entry before adding a note."
            )
            return
        plan_id = self.plan_list.item(row, 0).data(Qt.UserRole)
        try:
            self.store.add_plan_note(self.current_project_id, plan_id, note)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to save note", str(error))
            return
        self.load_project_files()
        self.plan_list.selectRow(row)
        self.plan_notes.clear()
        self.refresh_projects()

    def manage_plan_notes(self):
        row = self.plan_list.currentRow()
        if self.current_project_id is None or row < 0:
            QMessageBox.information(
                self, "Select an upload", "Select an upload before managing its notes."
            )
            return

        filename_item = self.plan_list.item(row, 0)
        plan_id = filename_item.data(Qt.UserRole)
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Manage notes for {filename_item.text()}")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Double-click a note to edit it."))

        notes_list = QListWidget()
        notes_list.setObjectName("planNotesList")
        notes_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for note in self.plan_list.item(row, 5).text().splitlines():
            item = QListWidgetItem(note)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            notes_list.addItem(item)
        layout.addWidget(notes_list)

        note_actions = QHBoxLayout()
        edit_note_button = QPushButton("Edit Selected")
        edit_note_button.setObjectName("editSelectedNoteButton")

        def edit_selected_note():
            item = notes_list.currentItem()
            if item is not None:
                notes_list.editItem(item)

        edit_note_button.clicked.connect(edit_selected_note)
        delete_note_button = QPushButton("Delete Selected")
        delete_note_button.setObjectName("deleteSelectedNotesButton")

        def delete_selected_notes():
            for item in notes_list.selectedItems():
                notes_list.takeItem(notes_list.row(item))

        delete_note_button.clicked.connect(delete_selected_notes)
        note_actions.addWidget(edit_note_button)
        note_actions.addWidget(delete_note_button)
        note_actions.addStretch()
        layout.addLayout(note_actions)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        notes = [
            notes_list.item(index).text().strip()
            for index in range(notes_list.count())
        ]
        try:
            self.store.set_plan_notes(
                self.current_project_id, plan_id, notes
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to update notes", str(error))
            return
        self.load_project_files()
        self.plan_list.selectRow(row)
        self.refresh_projects()

    def choose_plan_files(self):
        if self.current_project_id is None:
            QMessageBox.information(self, "No project open", "Create or open a project before uploading plans.")
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Choose plans", "", "Plans (*.pdf *.png *.jpg *.jpeg)"
        )
        if files:
            try:
                prepared_files = [
                    (file, get_plan_page_count(file)) for file in files
                ]
                for file, page_count in prepared_files:
                    self.store.import_plan_file(
                        self.current_project_id, file, page_count=page_count
                    )
                self.refresh_projects()
            except (OSError, ValueError, sqlite3.Error) as error:
                QMessageBox.critical(self, "Plan import failed", str(error))
                self.load_project_files()
                return
            self.load_project_files()

    def prepare_plans(self):
        if not self.plan_files:
            QMessageBox.warning(self, "No plans", "Choose PDF or image plan files first.")
            return
        self.process_status.setText("Preparing plan pages locally...")
        self.progress.setValue(100)
        QMessageBox.information(self, "Preparation complete",
                                "Plan pages are prepared locally. Original source files remain available.")

    def configure_copilot_settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("GitHub Copilot settings")
        layout = QFormLayout(dialog)
        provider = QLabel("GitHub Copilot")
        model = QLineEdit(_configured_copilot_model(self.settings))
        layout.addRow("Provider:", provider)
        layout.addRow("Model name (use auto for plan-compatible selection):", model)
        layout.addRow("", QLabel("Sign in with Copilot CLI before analyzing plan pages."))
        buttons = QHBoxLayout()
        save = QPushButton("Save settings")
        cancel = QPushButton("Cancel")
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout.addRow(buttons)
        save.clicked.connect(dialog.accept)
        cancel.clicked.connect(dialog.reject)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        model_name = model.text().strip()
        if not model_name:
            QMessageBox.warning(self, "Invalid model", "Enter a GitHub Copilot model name.")
            return
        self.settings.setValue("copilot_model", model_name)
        QMessageBox.information(
            self, "Copilot settings saved", "Copilot model settings were saved locally."
        )

    def _select_pages_for_analysis(self, plans):
        dialog = QDialog(self)
        dialog.setWindowTitle("Select plan pages")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Choose the exact plan pages to prepare for analysis."))
        table = QTableWidget(0, 2)
        table.setObjectName("analysisPageTable")
        table.setHorizontalHeaderLabels(["Plan filename", "Page"])
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for plan in plans:
            try:
                page_count = get_plan_page_count(plan["stored_path"])
            except (OSError, ValueError) as error:
                raise PlanAnalysisError(
                    f"Unable to read {plan['original_name']}: {error}"
                ) from error
            for page_number in range(1, page_count + 1):
                row = table.rowCount()
                table.insertRow(row)
                filename = QTableWidgetItem(plan["original_name"])
                filename.setFlags(
                    filename.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                )
                filename.setCheckState(Qt.CheckState.Unchecked)
                filename.setData(Qt.ItemDataRole.UserRole, {
                    "plan_id": plan["id"],
                    "stored_path": plan["stored_path"],
                    "original_name": plan["original_name"],
                    "page_number": page_number,
                })
                table.setItem(row, 0, filename)
                table.setItem(row, 1, QTableWidgetItem(str(page_number)))
        layout.addWidget(table)

        buttons = QHBoxLayout()
        select_all_button = QPushButton("Select All")
        select_all_button.setObjectName("selectAllPagesButton")

        def update_select_all_label():
            items = [table.item(row, 0) for row in range(table.rowCount())]
            all_selected = bool(items) and all(
                item.checkState() == Qt.CheckState.Checked for item in items
            )
            select_all_button.setText("Select None" if all_selected else "Select All")

        def toggle_all_pages():
            items = [table.item(row, 0) for row in range(table.rowCount())]
            all_selected = bool(items) and all(
                item.checkState() == Qt.CheckState.Checked for item in items
            )
            next_state = (
                Qt.CheckState.Unchecked if all_selected else Qt.CheckState.Checked
            )
            for item in items:
                item.setCheckState(next_state)

        table.itemChanged.connect(update_select_all_label)
        select_all_button.clicked.connect(toggle_all_pages)
        buttons = QHBoxLayout()
        continue_button = QPushButton("Continue")
        cancel_button = QPushButton("Cancel")
        buttons.addWidget(select_all_button)
        buttons.addStretch()
        buttons.addWidget(continue_button)
        buttons.addWidget(cancel_button)
        update_select_all_label()
        layout.addLayout(buttons)
        continue_button.clicked.connect(dialog.accept)
        cancel_button.clicked.connect(dialog.reject)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return []
        return [
            table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            for row in range(table.rowCount())
            if table.item(row, 0).checkState() == Qt.CheckState.Checked
        ]

    def analyze_pages(self):
        if self.analysis_worker is not None and self.analysis_worker.isRunning():
            return
        if self.current_project_id is None:
            QMessageBox.information(
                self, "No project open", "Open a project before analyzing plan pages."
            )
            return
        selected_ids = {
            self.plan_list.item(row, 0).data(Qt.ItemDataRole.UserRole)
            for row in range(self.plan_list.rowCount())
            if self.plan_list.item(row, 0).checkState() == Qt.CheckState.Checked
        }
        plans = [
            plan for plan in self.store.list_plan_files(self.current_project_id)
            if plan["id"] in selected_ids
        ]
        if not plans:
            QMessageBox.information(
                self, "No plans selected", "Select at least one uploaded plan first."
            )
            return
        try:
            selected_pages = self._select_pages_for_analysis(plans)
        except PlanAnalysisError as error:
            self.process_status.setText("Plan preparation failed.")
            QMessageBox.critical(self, "Unable to prepare plan pages", str(error))
            return
        if not selected_pages:
            self.process_status.setText("Cancelled: no plan data was sent.")
            return

        self.process_status.setText("Preparing selected plan pages locally...")
        self.progress.setValue(25)
        try:
            prepared_pages = [
                prepare_plan_page(
                    page["stored_path"],
                    page["plan_id"],
                    page["original_name"],
                    page["page_number"],
                )
                for page in selected_pages
            ]
        except (OSError, PlanAnalysisError) as error:
            self.progress.setValue(0)
            self.process_status.setText("Plan preparation failed.")
            QMessageBox.critical(self, "Unable to prepare plan pages", str(error))
            return

        model = _configured_copilot_model(self.settings)
        consent_dialog = CopilotConsentDialog(
            [page.source_reference for page in prepared_pages], model, self
        )
        if consent_dialog.exec() != QDialog.DialogCode.Accepted:
            self.progress.setValue(0)
            self.process_status.setText("Cancelled: no plan data was sent.")
            return

        self.analysis_worker = AnalysisWorker(
            self.current_project_id, prepared_pages, model
        )
        self.analysis_worker.completed.connect(self._analysis_completed)
        self.analysis_worker.failed.connect(self._analysis_failed)
        self.analysis_worker.cancelled.connect(self._analysis_cancelled)
        self.analysis_worker.finished.connect(self.analysis_worker.deleteLater)
        self.analyze_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.process_status.setText("Sending approved pages to GitHub Copilot...")
        self.progress.setRange(0, 0)
        self.analysis_worker.start()

    def _analysis_completed(self, project_id, candidates):
        self.analysis_worker = None
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.analyze_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        if isinstance(candidates, dict):
            floor_suggestions = candidates.get("floor_suggestions", [])
            candidates = candidates.get("observations", [])
        else:
            floor_suggestions = []
        try:
            self.store.add_candidate_observations(project_id, candidates)
            self.store.save_page_floor_suggestions(
                project_id, floor_suggestions
            )
        except (sqlite3.Error, ValueError) as error:
            self.progress.setValue(0)
            self.process_status.setText("Unable to save candidate observations.")
            QMessageBox.critical(self, "Unable to save analysis", str(error))
            return
        if self.current_project_id == project_id:
            self.load_candidate_observations()
        if candidates or floor_suggestions:
            self.process_status.setText(
                f"Analysis complete: {len(candidates)} unconfirmed candidate "
                f"observations and {len(floor_suggestions)} floor suggestions "
                "were saved to the originating project."
            )
        else:
            self.process_status.setText(
                "No visible measurements were found; manual entry and floor review remain available."
            )

    def _analysis_failed(self, message):
        self.analysis_worker = None
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.analyze_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.process_status.setText(
            "Copilot analysis failed; manual entry remains available."
        )
        QMessageBox.critical(self, "Copilot analysis failed", message)

    def _analysis_cancelled(self):
        self.analysis_worker = None
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.analyze_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.process_status.setText(
            "Operation cancelled; no candidate results were saved."
        )

    def load_candidate_observations(self):
        self.review_table.setRowCount(0)
        if self.current_project_id is None:
            return
        for candidate in self.store.list_candidate_observations(self.current_project_id):
            if candidate["status"] != "unconfirmed":
                continue
            row = self.review_table.rowCount()
            self.review_table.insertRow(row)
            status = "Unconfirmed"
            if candidate["uncertainty_status"] == "uncertain":
                status += "; uncertain"
            if candidate["validation_error"]:
                status += "; unit needs review"
            values = (
                candidate["name"],
                candidate["value"],
                candidate["unit"],
                candidate["source_page"],
                candidate["evidence"],
                status,
                "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.review_table.setItem(row, column, item)
            self._set_review_actions(row, [
                (
                    "Review / confirm",
                    lambda _checked=False, candidate_id=candidate["id"]:
                        self.review_candidate(candidate_id),
                )
            ])
        for measurement in self.store.list_measurements(self.current_project_id):
            row = self.review_table.rowCount()
            self.review_table.insertRow(row)
            dimension_label = DIMENSION_DEFINITIONS[
                measurement["dimension_key"]
            ][0]
            values = (
                measurement["name"],
                f"{measurement['value']:g}",
                measurement["unit"],
                measurement["source_page"],
                measurement["evidence"],
                f"Confirmed as {dimension_label}",
                "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.review_table.setItem(row, column, item)
            self._set_review_actions(row, [
                (
                    "Edit",
                    lambda _checked=False, measurement_id=measurement["id"]:
                        self.edit_measurement(measurement_id),
                ),
                (
                    "Remove",
                    lambda _checked=False, measurement_id=measurement["id"]:
                        self.remove_measurement(measurement_id),
                ),
            ])
        self.resize_review_table()

    def _set_review_actions(self, row, actions):
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(4)
        for label, callback in actions:
            button = QPushButton(label)
            button.clicked.connect(callback)
            layout.addWidget(button)
        self.review_table.setCellWidget(row, 6, container)

    def cancel_operation(self):
        if self.analysis_worker is not None and self.analysis_worker.isRunning():
            self.analysis_worker.cancel()
            self.cancel_button.setEnabled(False)
            self.process_status.setText(
                "Cancellation requested; waiting for the active Copilot request to finish."
            )
            return
        self.progress.setValue(0)
        self.process_status.setText("Operation cancelled.")

    def add_measurement(self):
        if self.current_project_id is None:
            QMessageBox.information(
                self, "No project", "Create or open a project before adding measurements."
            )
            return
        dialog = MeasurementReviewDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_review_measurement(dialog)

    def review_candidate(self, candidate_id):
        if self.current_project_id is None:
            return
        candidate = next(
            (
                item for item in self.store.list_candidate_observations(
                    self.current_project_id
                )
                if item["id"] == candidate_id
                and item["status"] == "unconfirmed"
            ),
            None,
        )
        if candidate is None:
            return
        candidate["dimension_key"] = ""
        dialog = MeasurementReviewDialog(
            candidate, self, requires_verification=True
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_review_measurement(dialog, candidate_id=candidate_id)

    def edit_measurement(self, measurement_id):
        if self.current_project_id is None:
            return
        measurement = next(
            (
                item for item in self.store.list_measurements(
                    self.current_project_id
                )
                if item["id"] == measurement_id
            ),
            None,
        )
        if measurement is None:
            return
        dialog = MeasurementReviewDialog(measurement, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_review_measurement(
                dialog, measurement_id=measurement_id
            )

    def _save_review_measurement(self, dialog, measurement_id=None,
                                 candidate_id=None):
        if self.current_project_id is None:
            return
        try:
            values = dialog.measurement()
            floor_label = self.store.floor_for_source_page(
                self.current_project_id, values["source_page"]
            )
            self.store.save_measurement(
                self.current_project_id,
                values["name"],
                values["value"],
                values["unit"],
                values["source_page"],
                values["evidence"],
                values["dimension_key"],
                measurement_id=measurement_id,
                candidate_id=candidate_id,
                floor_label=floor_label,
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to save measurement", str(error))
            return
        self.load_candidate_observations()
        self._load_saved_estimate()

    def review_floor_assignments(self):
        if self.current_project_id is None:
            QMessageBox.information(
                self, "No project", "Open a project before assigning plan floors."
            )
            return
        pages = self.store.list_page_floor_assignments(self.current_project_id)
        if not pages:
            QMessageBox.information(
                self, "No plan pages", "Upload plan pages before assigning floors."
            )
            return
        dialog = FloorAssignmentDialog(pages, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.store.confirm_page_floors(
                self.current_project_id, dialog.assignments()
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to save floor assignments", str(error))
            return
        self._load_saved_estimate()

    def remove_measurement(self, measurement_id):
        if self.current_project_id is None:
            return
        answer = QMessageBox.question(
            self, "Remove measurement",
            "Remove this confirmed dimension from the project?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.delete_measurement(self.current_project_id, measurement_id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to remove measurement", str(error))
            return
        self.load_candidate_observations()
        self._load_saved_estimate()

    def resize_review_table(self):
        self.review_table.resizeColumnsToContents()
        self.estimate_table.resizeColumnsToContents()

    def open_source_plan(self):
        row = self.plan_list.currentRow()
        if row < 0:
            QMessageBox.information(self, "No upload selected", "Select an upload before opening its source.")
            return
        import os
        source_path = self.plan_list.item(row, 0).data(Qt.UserRole + 1)
        os.startfile(source_path)

    def _calculate_multi_floor_items(self, measurements, floor_labels):
        shared_labels = {"", "building-wide", "roof / building-wide"}
        floor_inputs = {label: {} for label in floor_labels}
        floor_sources = {label: {} for label in floor_labels}
        shared_inputs = {}
        shared_sources = {}
        for measurement in measurements:
            label = measurement["floor_label"]
            if label.casefold() in shared_labels:
                shared_inputs[measurement["dimension_key"]] = measurement["value"]
                shared_sources[measurement["dimension_key"]] = (
                    measurement["source_page"]
                )
            elif label in floor_inputs:
                floor_inputs[label][measurement["dimension_key"]] = (
                    measurement["value"]
                )
                floor_sources[label][measurement["dimension_key"]] = (
                    measurement["source_page"]
                )

        first_floor = floor_labels[0]
        first_dimensions = dict(shared_inputs)
        first_dimensions.update(floor_inputs[first_floor])
        first_sources = dict(shared_sources)
        first_sources.update(floor_sources[first_floor])
        dialog = EstimateInputDialog(
            first_dimensions,
            self,
            context_label=first_floor,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        selected_types = dialog.selected_types()
        floor_types = [
            estimate_type for estimate_type in selected_types
            if estimate_type in {"Wall framing", "Wall sheathing"}
        ]
        global_types = [
            estimate_type for estimate_type in selected_types
            if estimate_type not in {"Wall framing", "Wall sheathing"}
        ]
        manual_dimensions = dialog.manual_dimensions()
        first_dimensions.update(manual_dimensions)
        first_sources.update({
            key: f"Estimator input — {first_floor}"
            for key in manual_dimensions
        })
        manual_records = []
        floor_keys = {
            key for estimate_type in floor_types
            for key in ESTIMATE_REQUIREMENTS[estimate_type]
        }
        for key, value in manual_dimensions.items():
            manual_records.append((
                key,
                value,
                first_floor if key in floor_keys else "Building-wide",
            ))

        floor_rows = []
        global_dimensions = dict(first_dimensions)
        global_sources = dict(first_sources)
        if global_types:
            global_items = calculate_selected_estimates(
                global_types,
                global_dimensions,
                global_sources,
                include_unrounded=True,
            )
        else:
            global_items = []

        for index, floor_label in enumerate(floor_labels):
            dimensions = dict(shared_inputs)
            dimensions.update(floor_inputs[floor_label])
            sources = dict(shared_sources)
            sources.update(floor_sources[floor_label])
            if index == 0:
                dimensions.update(manual_dimensions)
                sources.update(first_sources)
                selected_floor_types = floor_types
            elif floor_types:
                floor_dialog = EstimateInputDialog(
                    dimensions,
                    self,
                    available_types=floor_types,
                    preselected_types=floor_types,
                    fixed_selection=True,
                    context_label=floor_label,
                )
                if floor_dialog.exec() != QDialog.DialogCode.Accepted:
                    return None
                floor_manual = floor_dialog.manual_dimensions()
                dimensions.update(floor_manual)
                sources.update({
                    key: f"Estimator input — {floor_label}"
                    for key in floor_manual
                })
                manual_records.extend(
                    (key, value, floor_label)
                    for key, value in floor_manual.items()
                )
                selected_floor_types = floor_dialog.selected_types()
            else:
                selected_floor_types = []

            if selected_floor_types:
                items = calculate_selected_estimates(
                    selected_floor_types,
                    dimensions,
                    sources,
                    include_unrounded=True,
                )
                for item in items:
                    floor_item = dict(item)
                    floor_item["item"] = f"{floor_label} — {item['item']}"
                    floor_rows.append(floor_item)

        totals = {}
        for item in floor_rows:
            key = (
                item["group"],
                item["item"].split(" — ", 1)[1],
                item["unit"],
                item["waste_factor"],
            )
            if key not in totals:
                totals[key] = {
                    "items": [],
                    "base": 0.0,
                    "final": 0.0,
                }
            totals[key]["items"].append(item)
            totals[key]["base"] += item.get(
                "_base_quantity_raw", float(item["base_quantity"])
            )
            totals[key]["final"] += item.get(
                "_final_quantity_raw", float(item["final_quantity"])
            )

        def display_number(value, unit):
            if unit in {"pieces", "sheets"}:
                return str(math.ceil(value))
            return f"{value:.2f}".rstrip("0").rstrip(".")

        total_items = []
        for (group, item_name, unit, waste), total in totals.items():
            source_pages = dict.fromkeys(
                page
                for item in total["items"]
                for page in item["source_page"].split("; ")
            )
            total_items.append({
                "group": group,
                "item": f"Total — {item_name}",
                "base_quantity": display_number(total["base"], unit),
                "waste_factor": waste,
                "final_quantity": display_number(total["final"], unit),
                "unit": unit,
                "source_page": "; ".join(source_pages),
                "assumptions": (
                    f"Sum of {item_name.lower()} across "
                    f"{len(floor_labels)} confirmed floors."
                ),
                "review_status": "Draft",
            })

        for item in floor_rows:
            item.pop("_base_quantity_raw", None)
            item.pop("_final_quantity_raw", None)
        return [*floor_rows, *total_items, *global_items], manual_records

    def calculate(self):
        if not self.current_project_id:
            QMessageBox.information(self, "No project", "Create or open a project before calculating.")
            return
        confirmed_measurements = self.store.list_measurements(
            self.current_project_id
        )
        page_assignments = self.store.list_page_floor_assignments(
            self.current_project_id
        )
        floor_labels = sorted({
            page["confirmed_floor"]
            for page in page_assignments
            if page["confirmed_floor"]
            and page["confirmed_floor"].casefold()
            not in {"building-wide", "roof / building-wide"}
        })
        if any(not page["confirmed_floor"] for page in page_assignments):
            QMessageBox.information(
                self,
                "Confirm plan floors",
                "Review and confirm a floor assignment for every plan page before calculating.",
            )
            return
        if len(floor_labels) > 1:
            try:
                result = self._calculate_multi_floor_items(
                    confirmed_measurements,
                    floor_labels,
                )
                if result is None:
                    return
                items, manual_records = result
                for key, value, floor_label in manual_records:
                    label, unit = DIMENSION_DEFINITIONS[key]
                    self.store.save_measurement(
                        self.current_project_id,
                        label,
                        value,
                        unit,
                        f"Estimator input — {floor_label}",
                        "Specified by estimator because the plan did not provide it.",
                        key,
                        floor_label=floor_label,
                    )
                self.store.save_estimate(self.current_project_id, items)
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.critical(
                    self, "Unable to calculate estimate", str(error)
                )
                return
            self.saved_estimate = True
            self.measurements_changed = False
            self.calculate_button.setText("Recalculate")
            self._display_estimate(items, "draft")
            self.navigate("Estimate")
            return

        dimensions = {
            item["dimension_key"]: item["value"]
            for item in confirmed_measurements
        }
        sources = {
            item["dimension_key"]: item["source_page"]
            for item in confirmed_measurements
        }
        dialog = EstimateInputDialog(dimensions, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            manual_dimensions = dialog.manual_dimensions()
            dimensions.update(manual_dimensions)
            sources.update({
                key: "Estimator specified" for key in manual_dimensions
            })
            items = calculate_selected_estimates(
                dialog.selected_types(), dimensions, sources
            )
            for key, value in manual_dimensions.items():
                label, unit = DIMENSION_DEFINITIONS[key]
                self.store.save_measurement(
                    self.current_project_id,
                    label,
                    value,
                    unit,
                    "Estimator input",
                    "Specified by estimator because the plan did not provide it.",
                    key,
                )
            self.store.save_estimate(self.current_project_id, items)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to calculate estimate", str(error))
            return
        self.saved_estimate = True
        self.measurements_changed = False
        self.calculate_button.setText("Recalculate")
        self._display_estimate(items, "draft")
        self.navigate("Estimate")

    def _load_saved_estimate(self):
        estimate = self.store.get_estimate(self.current_project_id)
        self.saved_estimate = estimate is not None
        self.measurements_changed = False
        self.calculate_button.setText("Recalculate" if self.saved_estimate else "Calculate")
        if estimate is None:
            self.estimate_table.setRowCount(0)
            self.estimate_summary.setText("No estimate calculated.")
            self.empty_state.setText("")
            self.set_estimate_actions(False)
            return
        self._display_estimate(estimate["items"], estimate["status"])

    def _display_estimate(self, items, status):
        finalized = status == "finalized"
        stale = status == "stale"
        review_status = (
            "Needs recalculation" if stale
            else "Finalized" if finalized
            else "Draft"
        )
        self.estimate_table.setRowCount(len(items))
        for row, item in enumerate(items):
            values = (
                item["group"],
                item["item"],
                item["base_quantity"],
                item["waste_factor"],
                item["final_quantity"],
                item["unit"],
                item["source_page"],
                item["assumptions"],
                review_status,
            )
            for column, value in enumerate(values):
                self.estimate_table.setItem(row, column, QTableWidgetItem(str(value)))
        self.estimate_summary.setText(
            "Estimate finalized locally." if finalized
            else "Measurements changed. Recalculate before finalizing or exporting."
            if stale else "Draft estimate ready for review."
        )
        self.empty_state.setText("")
        self.set_estimate_actions(not stale, finalized)
        self.resize_review_table()

    def set_estimate_actions(self, enabled, finalized=False):
        self.export_pdf_button.setEnabled(enabled)
        self.export_csv_button.setEnabled(enabled)
        self.finalize_button.setEnabled(enabled and not finalized)
        self.finalize_button.setText(
            "Estimate Finalized" if finalized else "Finalize Estimate"
        )

    def finalize_estimate(self):
        if self.current_project_id is None:
            QMessageBox.information(
                self, "No project", "Create or open a project before finalizing."
            )
            return
        estimate = self.store.get_estimate(self.current_project_id)
        if estimate is None:
            QMessageBox.information(
                self, "No estimate", "Calculate an estimate before finalizing."
            )
            return
        if estimate["status"] == "stale":
            QMessageBox.information(
                self, "Recalculate estimate",
                "Confirmed dimensions changed. Recalculate before finalizing.",
            )
            return
        if estimate["status"] == "finalized":
            return
        try:
            self.store.save_estimate(
                self.current_project_id, estimate["items"], status="finalized"
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to finalize estimate", str(error))
            return
        self._display_estimate(estimate["items"], "finalized")
        QMessageBox.information(
            self, "Estimate finalized", "The estimate is finalized locally."
        )

    def export_estimate(self, format_name):
        suffix = ".pdf" if format_name == "pdf" else ".csv"
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export {format_name.upper()}", "", f"{format_name.upper()} (*{suffix})"
        )
        if not path:
            return
        if format_name == "csv":
            with open(path, "w", newline="", encoding="utf-8") as output:
                writer = csv.writer(output)
                writer.writerow([self.estimate_table.horizontalHeaderItem(i).text()
                                 for i in range(self.estimate_table.columnCount())])
                for row in range(self.estimate_table.rowCount()):
                    writer.writerow([
                        self.estimate_table.item(row, column).text()
                        if self.estimate_table.item(row, column) else ""
                        for column in range(self.estimate_table.columnCount())
                    ])
        else:
            if Path(path).suffix.lower() != ".pdf":
                path += ".pdf"
            try:
                self._write_estimate_pdf(path)
                with open(path, "rb") as exported_pdf:
                    if exported_pdf.read(5) != b"%PDF-":
                        raise OSError("The PDF writer did not produce a valid PDF file.")
            except (OSError, RuntimeError, ValueError) as error:
                QMessageBox.critical(
                    self, "PDF export failed", f"Could not export the PDF report: {error}"
                )
                return
            QMessageBox.information(
                self, "PDF export", f"PDF report exported to: {path}"
            )

    def _write_estimate_pdf(self, path):
        project_name = next(
            (
                name
                for project_id, name, _created_at, _updated_at
                in self.store.list_projects()
                if project_id == self.current_project_id
            ),
            "Estimate",
        )
        estimate = self.store.get_estimate(self.current_project_id)
        status = estimate["status"].capitalize() if estimate else "Estimate"
        headers = [
            self.estimate_table.horizontalHeaderItem(column).text()
            for column in range(self.estimate_table.columnCount())
        ]
        header_html = "".join(
            f"<th>{html.escape(header)}</th>" for header in headers
        )
        rows_html = []
        for row in range(self.estimate_table.rowCount()):
            cells = []
            for column in range(self.estimate_table.columnCount()):
                item = self.estimate_table.item(row, column)
                value = item.text() if item is not None else ""
                cells.append(f"<td>{html.escape(value)}</td>")
            rows_html.append(f"<tr>{''.join(cells)}</tr>")

        report_html = f"""
            <html>
            <head>
              <style>
                body {{ font-family: Arial, sans-serif; font-size: 8pt; }}
                h1 {{ font-size: 18pt; }}
                table {{ border-collapse: collapse; width: 100%; }}
                th, td {{ border: 1px solid #444; padding: 4px; vertical-align: top; }}
                th {{ background-color: #e8eef5; }}
              </style>
            </head>
            <body>
              <h1>Estimate Report</h1>
              <p><b>Project:</b> {html.escape(project_name)}<br>
                 <b>Status:</b> {html.escape(status)}</p>
              <table>
                <thead><tr>{header_html}</tr></thead>
                <tbody>{''.join(rows_html)}</tbody>
              </table>
            </body>
            </html>
        """
        writer = QPdfWriter(path)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
        writer.setPageOrientation(QPageLayout.Orientation.Landscape)
        writer.setPageMargins(
            QMarginsF(36, 36, 36, 36), QPageLayout.Unit.Point
        )
        document = QTextDocument()
        document.setHtml(report_html)
        document.print_(writer)

    def toggle_theme(self, dark):
        self.apply_theme("dark" if dark else "light")

    def apply_theme(self, theme):
        dark = str(theme).lower() == "dark"
        self.theme_button.setChecked(dark)
        self.theme_button.setText("Light theme" if dark else "Dark theme")
        self.settings.setValue("theme", "dark" if dark else "light")
        if dark:
            colors = ("#20252B", "#292F36", "#E7EDF3", "#3A424C", "#70A6D8")
        else:
            colors = ("#F4F7FA", "#FFFFFF", "#1F2933", "#D6DEE7", "#2768A8")
        background, surface, text, border, accent = colors
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background: {background}; color: {text}; }}
            #sidebar {{ background: {surface}; border-right: 1px solid {border}; min-width: 170px; }}
            #appTitle {{ font-size: 16pt; font-weight: bold; padding: 4px 8px 18px 8px; }}
            QPushButton {{ background: {surface}; color: {text}; border: 1px solid {border};
                           border-radius: 4px; padding: 8px 12px; }}
            QPushButton:hover {{ border: 2px solid {accent}; padding: 7px 11px; }}
            QPushButton:checked {{ background: {accent}; color: white; border: 2px solid {accent}; }}
            QPushButton[selected="true"] {{ background: {accent}; color: white; }}
            QListWidget, QTableWidget, QLineEdit, QProgressBar {{ background: {surface}; color: {text};
                border: 1px solid {border}; }}
            QHeaderView::section {{ background: {surface}; color: {text}; border: 1px solid {border};
                border-left: none; padding: 8px; font-weight: bold; }}
            #pageTitle {{ margin-bottom: 4px; }}
        """)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    window = EstimatingApp()
    window.show()
    return app.exec()


InteractiveEstimatingApp = EstimatingApp
EstimatingToolWindow = EstimatingApp
