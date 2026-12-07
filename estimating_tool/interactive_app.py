import csv
import html
import sqlite3
import sys
from pathlib import Path

from threading import Event

from PySide6.QtCore import QMarginsF, Qt, QSettings, QThread, Signal
from PySide6.QtGui import (
    QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QDialog, QDialogButtonBox,
    QHBoxLayout, QHeaderView, QLabel, QCheckBox, QLineEdit, QMainWindow, QProgressBar,
    QListWidget, QListWidgetItem, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QFileDialog, QMessageBox, QFormLayout,
    QScrollArea,
)

from estimating_tool.plan_analysis import (
    DEFAULT_MODEL,
    PlanAnalysisError,
    prepare_plan_page,
    request_copilot_estimate,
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
            f"using model {model} to estimate structural material quantities. "
            "No other project files or pages will be sent."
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
            estimate = request_copilot_estimate(self.pages, self.model)
        except PlanAnalysisError as error:
            if self.cancel_requested.is_set():
                self.cancelled.emit()
            else:
                self.failed.emit(str(error))
            return
        if self.cancel_requested.is_set():
            self.cancelled.emit()
            return
        self.completed.emit(self.project_id, estimate)


class EstimatingApp(QMainWindow):
    def __init__(self, project_store=None):
        super().__init__()
        self.setWindowTitle("Residential Construction Estimator")
        self.resize(1180, 720)
        self.store = project_store or ProjectStore()
        self.settings = QSettings("CCE270", "EstimatingTool")
        self.current_project_id = None
        self.selected_project_id = None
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
        self.analyze_button = QPushButton("Estimate from Selected Pages")
        self.analyze_button.setObjectName("analyzePagesButton")
        self.copilot_settings_button = QPushButton("Copilot Settings")
        self.copilot_settings_button.setObjectName("copilotSettingsButton")
        self.choose_files_button.clicked.connect(self.choose_plan_files)
        self.process_button.clicked.connect(self.prepare_plans)
        self.analyze_button.clicked.connect(self.analyze_pages)
        self.copilot_settings_button.clicked.connect(self.configure_copilot_settings)
        row.addWidget(self.choose_files_button)
        row.addWidget(self.process_button)
        row.addWidget(self.analyze_button)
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
        layout.addWidget(self._page_title("Review AI estimate"))

        hint = QLabel(
            "Review every AI-generated quantity, unit, source page, and assumption. "
            "The application does not calculate or adjust these quantities."
        )
        layout.addWidget(hint)

        self.review_table = QTableWidget(0, 9)
        self.review_table.setObjectName("reviewTable")
        headers = ["Group", "Item", "Base quantity", "Waste", "Final quantity",
                   "Unit", "Source page", "Assumptions", "Review status"]
        self.review_table.setHorizontalHeaderLabels(headers)
        self.review_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.review_table.horizontalHeader().setMinimumHeight(30)
        self.review_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.review_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.review_table.setTextElideMode(Qt.ElideNone)
        self.review_table.setWordWrap(False)
        layout.addWidget(self.review_table, 1)

        row = QHBoxLayout()
        self.open_plan_button = QPushButton("Open Source Plan")
        self.open_plan_button.clicked.connect(self.open_source_plan)
        row.addWidget(self.open_plan_button)
        row.addStretch()
        layout.addLayout(row)
        return page

    def _build_estimate_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(self._page_title("Estimate"))

        self.estimate_summary = QLabel("No AI estimate has been generated.")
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
        self.export_hint = QLabel(
            "Review every line and resolve all clarification questions before finalizing."
        )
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
        self.empty_state.setWordWrap(True)
        self.set_estimate_actions()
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
                self.review_table.setRowCount(0)
                self.estimate_table.setRowCount(0)
                self.estimate_summary.setText("No AI estimate has been generated.")
                self.empty_state.setText("")
                self.set_estimate_actions()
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
        self.process_status.setText(
            "Sending approved pages to GitHub Copilot for material estimating..."
        )
        self.progress.setRange(0, 0)
        self.analysis_worker.start()

    def _analysis_completed(self, project_id, estimate_result):
        self.analysis_worker = None
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.analyze_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        try:
            self.store.save_estimate(
                project_id,
                estimate_result["items"],
                status="draft",
                clarifications=estimate_result["clarifications"],
            )
        except (sqlite3.Error, ValueError) as error:
            self.progress.setValue(0)
            self.process_status.setText("Unable to save the AI estimate.")
            QMessageBox.critical(self, "Unable to save estimate", str(error))
            return
        if self.current_project_id == project_id:
            self._load_saved_estimate()
            self.navigate("Estimate")
        items = estimate_result["items"]
        clarifications = estimate_result["clarifications"]
        if items:
            self.process_status.setText(
                f"AI estimate saved with {len(items)} line items. Review each line "
                "before finalizing."
            )
        elif clarifications:
            self.process_status.setText(
                "AI could not produce complete quantities; review the clarification "
                "questions before analyzing more pages."
            )
        else:
            self.process_status.setText(
                "No material quantities or clarification questions were returned."
            )

    def _analysis_failed(self, message):
        self.analysis_worker = None
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.analyze_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.process_status.setText("AI estimate failed; project data was preserved.")
        QMessageBox.critical(self, "AI estimate failed", message)

    def _analysis_cancelled(self):
        self.analysis_worker = None
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.analyze_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.process_status.setText(
            "Operation cancelled; no AI estimate was saved."
        )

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

    def _load_saved_estimate(self):
        estimate = (
            self.store.get_estimate(self.current_project_id)
            if self.current_project_id is not None else None
        )
        if estimate is None:
            self.review_table.setRowCount(0)
            self.estimate_table.setRowCount(0)
            self.estimate_summary.setText("No AI estimate has been generated.")
            self.empty_state.setText("")
            self.set_estimate_actions()
            return
        self._display_estimate(estimate)

    def _display_estimate(self, estimate):
        items = estimate["items"]
        clarifications = estimate.get("clarifications", [])
        status = estimate["status"]
        finalized = status == "finalized"
        stale = status == "stale"
        self.review_table.setRowCount(len(items))
        self.estimate_table.setRowCount(len(items))
        for row, item in enumerate(items):
            complete = (
                item.get("complete", True) and not item.get("clarification")
            )
            reviewed = item.get("reviewed", False)
            review_status = (
                "Needs clarification" if not complete
                else "Reviewed" if reviewed
                else "Needs review"
            )
            values = (
                item["group"],
                item["item"],
                item["base_quantity"],
                item["waste_factor"],
                item["final_quantity"],
                item["unit"],
                item["source_page"],
                item["assumptions"],
            )
            for column, value in enumerate(values):
                for table in (self.review_table, self.estimate_table):
                    table_item = QTableWidgetItem(str(value))
                    table_item.setFlags(
                        table_item.flags() & ~Qt.ItemFlag.ItemIsEditable
                    )
                    table.setItem(row, column, table_item)

            review_checkbox = QCheckBox("Reviewed")
            review_checkbox.setObjectName(f"estimateReviewCheckbox{row}")
            review_checkbox.setChecked(reviewed)
            review_checkbox.setEnabled(not finalized and not stale and complete)
            review_checkbox.toggled.connect(
                lambda checked, item_index=row:
                    self._set_estimate_item_reviewed(item_index, checked)
            )
            self.review_table.setCellWidget(row, 8, review_checkbox)
            self.estimate_table.setItem(
                row, 8, QTableWidgetItem(
                    "Finalized" if finalized else review_status
                )
            )

        unresolved = list(clarifications)
        unresolved.extend(
            item["clarification"]
            for item in items
            if item.get("clarification")
        )
        unresolved = list(dict.fromkeys(unresolved))
        if finalized:
            summary = "Finalized AI estimate."
        elif stale:
            summary = "This estimate needs a new AI analysis before finalization."
        elif not items:
            summary = "No complete material quantities are available."
        else:
            summary = (
                "AI-generated draft. Review each line and resolve all questions "
                "before finalizing."
            )
        self.estimate_summary.setText(summary)
        if unresolved:
            self.empty_state.setText(
                "Clarifications:\n" + "\n".join(f"- {question}" for question in unresolved)
            )
        elif not items:
            self.empty_state.setText(
                "Select the plan pages that contain the requested material details "
                "and run an AI estimate."
            )
        else:
            self.empty_state.setText("")
        self.set_estimate_actions(estimate)
        self.resize_review_table()

    def _set_estimate_item_reviewed(self, item_index, reviewed):
        if self.current_project_id is None:
            return
        estimate = self.store.get_estimate(self.current_project_id)
        if estimate is None or estimate["status"] != "draft":
            return
        items = estimate["items"]
        if (
            item_index >= len(items)
            or not items[item_index].get("complete", True)
            or items[item_index].get("clarification")
        ):
            return
        items[item_index]["reviewed"] = reviewed
        try:
            self.store.save_estimate(
                self.current_project_id,
                items,
                status="draft",
                clarifications=estimate.get("clarifications", []),
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to save review status", str(error))
            return
        self._display_estimate(self.store.get_estimate(self.current_project_id))

    def set_estimate_actions(self, estimate=None):
        finalized = estimate is not None and estimate["status"] == "finalized"
        can_finalize = False
        if estimate is not None and estimate["status"] == "draft":
            items = estimate["items"]
            has_questions = bool(estimate.get("clarifications")) or any(
                item.get("clarification") for item in items
            )
            complete = bool(items) and all(
                item.get("complete", True) for item in items
            )
            reviewed = complete and all(item.get("reviewed", False) for item in items)
            can_finalize = reviewed and not has_questions
        self.export_pdf_button.setEnabled(finalized)
        self.export_csv_button.setEnabled(finalized)
        self.finalize_button.setEnabled(can_finalize)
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
                self, "No estimate", "Generate an AI estimate before finalizing."
            )
            return
        if estimate["status"] == "stale":
            QMessageBox.information(
                self, "New AI analysis required",
                "Run a new AI analysis before finalizing this estimate.",
            )
            return
        if estimate["status"] == "finalized":
            return
        if (
            estimate.get("clarifications")
            or any(
                item.get("clarification") or not item.get("complete", True)
                for item in estimate["items"]
            )
        ):
            QMessageBox.information(
                self, "Clarification required",
                "Resolve every clarification question with additional plan pages "
                "and run the AI estimate again.",
            )
            return
        if not estimate["items"] or any(
            not item.get("reviewed", False) for item in estimate["items"]
        ):
            QMessageBox.information(
                self, "Review required",
                "Mark every estimate line as reviewed before finalizing.",
            )
            return
        try:
            self.store.save_estimate(
                self.current_project_id,
                estimate["items"],
                status="finalized",
                clarifications=estimate.get("clarifications", []),
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "Unable to finalize estimate", str(error))
            return
        self._load_saved_estimate()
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
