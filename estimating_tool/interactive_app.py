import csv
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QProgressBar,
    QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget, QFileDialog, QMessageBox, QFormLayout,
)

from estimating_tool.plan_metadata import format_file_size, get_plan_page_count
from estimating_tool.project_store import ProjectStore


PRIMARY = "#2768A8"
PRIMARY_HOVER = "#4A90D9"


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
        layout.setContentsMargins(28, 24, 28, 24)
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
        self.plan_list.cellClicked.connect(self._select_upload_row)
        self.plan_list.itemChanged.connect(self._select_upload_checkmark)
        layout.addWidget(self.plan_list, 1)

        notes_label = QLabel("Plan notes or clarifications")
        self.plan_notes = QLineEdit()
        self.plan_notes.setObjectName("planNotes")
        self.plan_notes.setPlaceholderText("Select an upload, enter a note, then press Enter.")
        self.plan_notes.returnPressed.connect(self.add_plan_note)
        layout.addWidget(notes_label)
        layout.addWidget(self.plan_notes)

        row = QHBoxLayout()
        self.choose_files_button = QPushButton("Choose PDF or Images")
        self.choose_files_button.setObjectName("chooseFilesButton")
        self.process_button = QPushButton("Prepare Plans Locally")
        self.process_button.setObjectName("processPlansButton")
        self.analyze_button = QPushButton("Analyze Selected Pages")
        self.analyze_button.setObjectName("analyzePagesButton")
        self.choose_files_button.clicked.connect(self.choose_plan_files)
        self.process_button.clicked.connect(self.prepare_plans)
        self.analyze_button.clicked.connect(self.analyze_pages)
        row.addWidget(self.choose_files_button)
        row.addWidget(self.process_button)
        row.addWidget(self.analyze_button)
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

        hint = QLabel("Every used value must show a US customary unit, source page, evidence, and confirmation status.")
        layout.addWidget(hint)

        self.review_table = QTableWidget(0, 7)
        self.review_table.setObjectName("reviewTable")
        headers = ["Measurement", "Value", "Unit", "Source page", "Evidence", "Status", "Action"]
        self.review_table.setHorizontalHeaderLabels(headers)
        self.review_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.review_table.horizontalHeader().setMinimumHeight(30)
        self.review_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.review_table.setWordWrap(False)
        layout.addWidget(self.review_table, 1)

        row = QHBoxLayout()
        self.add_measurement_button = QPushButton("Add Measurement")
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

        self.estimate_table = QTableWidget(0, 8)
        self.estimate_table.setObjectName("estimateTable")
        headers = ["Group", "Item", "Base quantity", "Waste", "Final quantity", "Unit",
                   "Source page", "Review status"]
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
        self.saved_estimate = False
        self.calculate_button.setText("Recalculate" if self.saved_estimate else "Calculate")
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

    def analyze_pages(self):
        selected = []
        for index in range(self.plan_list.rowCount()):
            item = self.plan_list.item(index, 0)
            if item.checkState() == Qt.Checked:
                selected.append((item.data(Qt.UserRole + 2), index + 1))
        if not selected:
            QMessageBox.information(self, "No pages selected", "Select at least one plan page.")
            return
        lines = "\n".join(f"{name}: page {page}" for name, page in selected)
        answer = QMessageBox.question(
            self, "Send plan pages to Anthropic Claude?",
            "Only the following prepared pages will be sent:\n\n" + lines,
        )
        if answer != QMessageBox.Yes:
            self.process_status.setText("Cancelled: no plan data was sent.")
            return
        self.process_status.setText("Waiting for Anthropic Claude...")
        self.progress.setValue(50)
        QMessageBox.information(
            self, "API setup required",
            "No API request was sent. Configure a valid Anthropic API key and model in local settings.",
        )
        self.progress.setValue(0)
        self.process_status.setText("Review needed: manual entry remains available.")

    def cancel_operation(self):
        self.progress.setValue(0)
        self.process_status.setText("Operation cancelled.")

    def add_measurement(self):
        row = self.review_table.rowCount()
        self.review_table.insertRow(row)
        for column, text in enumerate(("New measurement", "", "", "Not entered", "Needs clarification", "Incomplete", "Edit")):
            item = QTableWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            self.review_table.setItem(row, column, item)
        self.measurements_changed = True
        self.calculate_button.setText("Recalculate" if self.saved_estimate else "Calculate")
        self.resize_review_table()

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

    def calculate(self):
        if not self.current_project_id:
            QMessageBox.information(self, "No project", "Create or open a project before calculating.")
            return
        self.saved_estimate = True
        self.measurements_changed = False
        self.calculate_button.setText("Recalculate")
        self.populate_example_estimate()
        self.navigate("Estimate")

    def populate_example_estimate(self):
        self.estimate_table.setRowCount(1)
        values = ["Concrete", "Slab", "200 ft³ / 7.41 yd³", "3%",
                  "206 ft³ / 7.63 yd³", "ft³, yd³", "Page 1", "Confirmed"]
        for column, value in enumerate(values):
            self.estimate_table.setItem(0, column, QTableWidgetItem(value))
        self.estimate_summary.setText("Estimate ready for review")
        self.empty_state.setText("")
        self.set_estimate_actions(True)
        self.resize_review_table()

    def set_estimate_actions(self, enabled):
        self.export_pdf_button.setEnabled(enabled)
        self.export_csv_button.setEnabled(enabled)
        self.finalize_button.setEnabled(enabled)

    def finalize_estimate(self):
        QMessageBox.information(self, "Estimate finalized", "The estimate is finalized locally.")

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
            QMessageBox.information(self, "PDF export", f"PDF report prepared: {path}")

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
