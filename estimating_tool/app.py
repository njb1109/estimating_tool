from typing import Callable

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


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
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(32, 28, 32, 28)
        self.layout.setSpacing(18)
        self.layout.addWidget(SectionHeader(title, subtitle))


class EstimatorMainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Residential Estimator")
        self.resize(1180, 760)
        self.settings = QSettings("CCE270", "ResidentialEstimator")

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

        nav_items = (
            ("Project", self.build_project_page()),
            ("Upload", self.build_upload_page()),
            ("Review", self.build_review_page()),
            ("Estimate", self.build_estimate_page()),
        )
        for index, (label, page) in enumerate(nav_items):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName("navButton")
            if index == 0:
                button.setChecked(True)
            self.nav_buttons.addButton(button, index)
            sidebar_layout.addWidget(button)
            self.pages.addWidget(page)

        sidebar_layout.addStretch()
        self.status_label = QLabel("Project: Draft")
        self.status_label.setObjectName("statusText")
        sidebar_layout.addWidget(self.status_label)

        theme_button = QPushButton("Switch to Dark Theme")
        theme_button.setObjectName("themeButton")
        theme_button.clicked.connect(self.toggle_theme)
        sidebar_layout.addWidget(theme_button)
        self.theme_button = theme_button

        root_layout.addWidget(self.sidebar)
        root_layout.addWidget(self.pages)
        self.nav_buttons.idClicked.connect(self.pages.setCurrentIndex)

        saved_theme = self.settings.value("theme", "light")
        self.apply_theme(saved_theme)

    def build_project_page(self) -> QWidget:
        page = MainScreen("Projects", "Create or open a local residential estimate.")
        actions = QFrame()
        actions.setObjectName("flatSection")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(20, 18, 20, 18)
        actions_layout.setSpacing(12)

        create_button = QPushButton("Create New Project")
        create_button.setObjectName("primaryButton")
        open_button = QPushButton("Open Project")
        actions_layout.addWidget(create_button)
        actions_layout.addWidget(open_button)
        actions_layout.addStretch()
        page.layout.addWidget(actions)

        page.layout.addWidget(QLabel("Recent projects"))
        recent = QTableWidget(2, 3)
        recent.setHorizontalHeaderLabels(["Project", "Updated", "Status"])
        recent.setEditTriggers(QAbstractItemView.NoEditTriggers)
        recent.setSelectionBehavior(QAbstractItemView.SelectRows)
        recent.setRowCount(0)
        recent.setObjectName("dataTable")
        page.layout.addWidget(recent)
        page.layout.addStretch()
        return page

    def build_upload_page(self) -> QWidget:
        page = MainScreen("Plan Upload", "Import plans and prepare pages for local processing.")
        add_files = QPushButton("Add PDF or PNG/JPEG Files")
        add_files.setObjectName("primaryButton")
        page.layout.addWidget(add_files)

        file_row = QFrame()
        file_row.setObjectName("flatSection")
        file_layout = QVBoxLayout(file_row)
        file_layout.setContentsMargins(18, 16, 18, 16)
        file_layout.addWidget(QLabel("Selected plans"))
        file_layout.addWidget(QLabel("No plan files selected"))
        page.layout.addWidget(file_row)

        progress_label = QLabel("Ready to process")
        progress = QProgressBar()
        progress.setRange(0, 100)
        progress.setValue(0)
        cancel = QPushButton("Cancel Processing")
        cancel.setEnabled(False)
        page.layout.addWidget(progress_label)
        page.layout.addWidget(progress)
        page.layout.addWidget(cancel)
        page.layout.addStretch()
        return page

    def build_review_page(self) -> QWidget:
        page = MainScreen("Measurement Review", "Confirm extracted values before recalculation.")
        controls = QHBoxLayout()
        add_measurement = QPushButton("Enter Measurement")
        recalculate = QPushButton("Recalculate")
        recalculate.setObjectName("primaryButton")
        controls.addWidget(add_measurement)
        controls.addStretch()
        controls.addWidget(recalculate)
        page.layout.addLayout(controls)

        table = QTableWidget(3, 7)
        table.setHorizontalHeaderLabels(
            ["Measurement", "Value", "Unit", "Source Page", "Confidence", "Status", "Action"]
        )
        table.setObjectName("dataTable")
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        values = (
            ("Slab length", "20", "ft", "Page 2", "Confirmed", "Confirmed", "Edit"),
            ("Slab width", "30", "ft", "Page 2", "Confirmed", "Confirmed", "Edit"),
            ("Slab thickness", "4", "in", "Page 3", "Needs confirmation", "Incomplete", "Confirm"),
        )
        for row, data in enumerate(values):
            for column, text in enumerate(data):
                table.setItem(row, column, QTableWidgetItem(text))
        self.configure_table_sizing(table)
        page.layout.addWidget(table)

        evidence = QFrame()
        evidence.setObjectName("flatSection")
        evidence_layout = QVBoxLayout(evidence)
        evidence_layout.setContentsMargins(18, 16, 18, 16)
        evidence_layout.addWidget(QLabel("Calculation inputs"))
        evidence_layout.addWidget(QLabel("Formula: 20 ft x 30 ft x (4 in / 12 in/ft)"))
        evidence_layout.addWidget(QLabel("Open Source Plan in External Viewer"))
        page.layout.addWidget(evidence)
        return page

    def build_estimate_page(self) -> QWidget:
        page = MainScreen("Estimate", "Final quantities, assumptions, and export actions.")

        summary = QFrame()
        summary.setObjectName("estimateSummary")
        summary_layout = QGridLayout(summary)
        summary_layout.setContentsMargins(18, 14, 18, 14)
        summary_layout.addWidget(QLabel("Home area"), 0, 0)
        summary_layout.addWidget(QLabel("1,200 ft²"), 1, 0)
        summary_layout.addWidget(QLabel("Concrete"), 0, 1)
        summary_layout.addWidget(QLabel("206 ft³ / 7.63 yd³"), 1, 1)
        summary_layout.addWidget(QLabel("Review status"), 0, 2)
        summary_layout.addWidget(QLabel("Incomplete"), 1, 2)
        page.layout.addWidget(summary)

        table = QTableWidget(4, 8)
        table.setHorizontalHeaderLabels(
            ["Group", "Item", "Base", "Waste", "Final", "Unit", "Source", "Status"]
        )
        table.setObjectName("dataTable")
        rows = (
            ("Concrete", "Slab", "200 ft³", "3%", "206 ft³", "ft³", "Page 2", "Confirmed"),
            ("Wood framing", "Wall studs", "24 pieces", "5%", "26 pieces", "pieces", "Page 4", "Confirmed"),
            ("Wood framing", "Wall plates", "90 linear ft", "5%", "94.50 linear ft", "linear ft", "Page 4", "Confirmed"),
            ("Sheathing", "Wall sheets", "40 sheets", "5%", "42 sheets", "sheets", "Page 5", "Confirmed"),
        )
        for row, data in enumerate(rows):
            for column, text in enumerate(data):
                table.setItem(row, column, QTableWidgetItem(text))
        self.configure_table_sizing(table)
        page.layout.addWidget(table)

        export_row = QHBoxLayout()
        export_row.addStretch()
        export_pdf = QPushButton("Export PDF")
        export_csv = QPushButton("Export CSV")
        finalize = QPushButton("Finalize Estimate")
        finalize.setObjectName("primaryButton")
        export_row.addWidget(export_pdf)
        export_row.addWidget(export_csv)
        export_row.addWidget(finalize)
        page.layout.addLayout(export_row)
        return page

    def configure_table_sizing(self, table: QTableWidget) -> None:
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        table.setTextElideMode(Qt.ElideNone)
        table.setWordWrap(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setResizeContentsPrecision(-1)
        header.setMinimumHeight(34)
        table.resizeColumnsToContents()
        metrics = header.fontMetrics()
        for column in range(table.columnCount()):
            label = table.horizontalHeaderItem(column).text()
            header_width = metrics.horizontalAdvance(label) + 24
            table.setColumnWidth(column, max(table.columnWidth(column), header_width))

    def toggle_theme(self) -> None:
        current = self.settings.value("theme", "light")
        self.apply_theme("dark" if current == "light" else "light")

    def apply_theme(self, theme: str) -> None:
        theme = "dark" if theme == "dark" else "light"
        self.settings.setValue("theme", theme)
        self.theme_button.setText(
            "Switch to Light Theme" if theme == "dark" else "Switch to Dark Theme"
        )
        QApplication.instance().setStyleSheet(self.theme_stylesheet(theme))

    def theme_stylesheet(self, theme: str) -> str:
        if theme == "dark":
            colors = (
                "#151b23", "#1d2530", "#e6edf3", "#9da9b7",
                "#2f81f7", "#26374d", "#303946", "#58a6ff",
            )
        else:
            colors = (
                "#f4f7fa", "#ffffff", "#1d2633", "#667085",
                "#2563eb", "#e8eef8", "#dde4ec", "#1d4ed8",
            )
        (
            window, surface, text, muted, primary, selected,
            divider, focus,
        ) = colors
        return f"""
            QMainWindow, QWidget {{
                background: {window};
                color: {text};
                font-family: "Segoe UI";
                font-size: 13px;
            }}
            QLabel#screenTitle {{
                font-size: 24px;
                font-weight: 600;
            }}
            QLabel#supportingText, QLabel#statusText {{
                color: {muted};
            }}
            QLabel#appTitle {{
                font-size: 15px;
                font-weight: 600;
                padding-bottom: 6px;
            }}
            QFrame#sidebar {{
                background: {surface};
                border-right: 1px solid {divider};
            }}
            QPushButton {{
                border: 1px solid {divider};
                border-radius: 4px;
                padding: 9px 14px;
                background: {surface};
                color: {text};
                text-align: left;
            }}
            QPushButton:hover {{
                border-color: {focus};
            }}
            QPushButton#navButton {{
                border: none;
                padding: 10px 12px;
                background: transparent;
            }}
            QPushButton#navButton:checked {{
                background: {selected};
                color: {focus};
                font-weight: 600;
            }}
            QPushButton#themeButton {{
                text-align: center;
            }}
            QPushButton#primaryButton {{
                background: {primary};
                border-color: {primary};
                color: #ffffff;
                font-weight: 600;
                text-align: center;
            }}
            QFrame#flatSection {{
                background: {surface};
                border: 1px solid {divider};
                border-radius: 4px;
            }}
            QFrame#estimateSummary {{
                background: {surface};
                border-left: 4px solid {primary};
                border-top: 1px solid {divider};
                border-right: 1px solid {divider};
                border-bottom: 1px solid {divider};
            }}
            QTableWidget {{
                background: {surface};
                alternate-background-color: {window};
                gridline-color: {divider};
                border: 1px solid {divider};
            }}
            QHeaderView::section {{
                background: {surface};
                color: {text};
                border: none;
                border-bottom: 1px solid {divider};
                padding: 8px;
                font-weight: 600;
            }}
            QLineEdit {{
                background: {surface};
                border: 1px solid {divider};
                border-radius: 4px;
                padding: 8px;
            }}
            QProgressBar {{
                border: 1px solid {divider};
                border-radius: 4px;
                text-align: center;
                min-height: 18px;
            }}
            QProgressBar::chunk {{
                background: {primary};
            }}
        """
