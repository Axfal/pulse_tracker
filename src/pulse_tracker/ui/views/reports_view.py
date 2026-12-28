"""Tabular tracking data preview & Daily/Weekly/Monthly/Yearly download center."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import PALETTE
from pulse_tracker.core.analytics import format_duration
from pulse_tracker.core.exporter import export_csv, export_excel, export_json, export_pdf
from pulse_tracker.core.models import DashboardSnapshot, Timeframe, User
from pulse_tracker.ui.brand import get_vector_icon
from pulse_tracker.ui.widgets.cards import TimeframeSelector


class ReportsView(QWidget):
    """Tabular view of tracking data with Excel, CSV, PDF, and JSON exports."""

    timeframe_changed = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._snapshot: DashboardSnapshot | None = None
        self._user: User | None = None
        self._build_ui()

    def set_user(self, user: User | None) -> None:
        self._user = user

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(14)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title = QLabel("Tracking Data Tables & Downloads")
        title.setObjectName("PageTitle")
        title_col.addWidget(title)
        sub = QLabel("Inspect and export Daily, Weekly, Monthly, and Yearly tables locally")
        sub.setObjectName("MutedLabel")
        title_col.addWidget(sub)
        header.addLayout(title_col, 1)

        self.timeframe_bar = TimeframeSelector(Timeframe.DAILY)
        self.timeframe_bar.timeframe_changed.connect(self.timeframe_changed.emit)
        header.addWidget(self.timeframe_bar)
        root.addLayout(header)

        # Download Action Bar
        dl_card = QFrame()
        dl_card.setObjectName("HeroBanner")
        dl_lay = QHBoxLayout(dl_card)
        dl_lay.setContentsMargins(18, 12, 18, 12)
        dl_lay.setSpacing(10)

        self.export_info_lbl = QLabel("Ready to download current timeframe table")
        self.export_info_lbl.setStyleSheet("font-weight: 600;")
        self.export_info_lbl.setWordWrap(True)
        dl_lay.addWidget(self.export_info_lbl, 1)

        btn_xlsx = QPushButton("Download Excel (.xlsx)")
        btn_xlsx.setObjectName("PrimaryBtn")
        btn_xlsx.setIcon(get_vector_icon("download", "#FFFFFF", 16))
        btn_xlsx.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_xlsx.clicked.connect(lambda: self._export("xlsx"))

        btn_csv = QPushButton("Download CSV")
        btn_csv.setIcon(get_vector_icon("table", PALETTE["teal_dark"], 16))
        btn_csv.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_csv.clicked.connect(lambda: self._export("csv"))

        btn_pdf = QPushButton("Download PDF")
        btn_pdf.setIcon(get_vector_icon("download", PALETTE["teal_dark"], 16))
        btn_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_pdf.clicked.connect(lambda: self._export("pdf"))

        btn_json = QPushButton("JSON")
        btn_json.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_json.clicked.connect(lambda: self._export("json"))

        for b in (btn_xlsx, btn_csv, btn_pdf, btn_json):
            dl_lay.addWidget(b)
        root.addWidget(dl_card)

        # Tabbed Tables
        tbl_card = QFrame()
        tbl_card.setObjectName("Card")
        tc_lay = QVBoxLayout(tbl_card)
        tc_lay.setContentsMargins(16, 14, 16, 16)

        self.tabs = QTabWidget()
        self.period_table = self._make_table(["Period", "Active Time", "Idle Time", "Break Time", "Total Time"])
        self.apps_table = self._make_table(["Rank #", "Application", "Category", "Active Time", "Idle Time", "Total Time", "Share %"])
        self.web_apps_table = self._make_table(["Rank #", "Web App / Site", "Browser", "Category", "Active Time", "Idle Time", "Total Time"])
        self.browsers_table = self._make_table(["Rank #", "Browser", "Page / Tab Title", "Active Time", "Idle Time", "Total Time"])
        self.sessions_table = self._make_table(["Session #", "Status", "Check In", "Check Out", "Active Time", "Idle Time", "Break Time"])

        self.tabs.addTab(self.period_table, "Period Breakdown Table")
        self.tabs.addTab(self.apps_table, "Most Used Apps Table")
        self.tabs.addTab(self.web_apps_table, "Web Apps & Sites")
        self.tabs.addTab(self.browsers_table, "Browser Tabs Table")
        self.tabs.addTab(self.sessions_table, "Check-In / Break Log")
        tc_lay.addWidget(self.tabs)
        root.addWidget(tbl_card, 1)

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tbl.verticalHeader().setVisible(False)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        return tbl

    def render_snapshot(self, snapshot: DashboardSnapshot) -> None:
        self._snapshot = snapshot
        self.timeframe_bar.set_timeframe(snapshot.timeframe, emit=False)
        self.export_info_lbl.setText(
            f"{snapshot.timeframe.label} Table  •  "
            f"Active {format_duration(snapshot.total_active_seconds)}  |  "
            f"Idle {format_duration(snapshot.total_idle_seconds)}  |  "
            f"Break {format_duration(snapshot.total_break_seconds)}"
        )

        # Period breakdown
        self.period_table.setRowCount(len(snapshot.buckets))
        for r, b in enumerate(snapshot.buckets):
            vals = [
                b.label,
                format_duration(b.active_seconds),
                format_duration(b.idle_seconds),
                format_duration(b.break_seconds),
                format_duration(b.total_seconds),
            ]
            for c, v in enumerate(vals):
                self.period_table.setItem(r, c, QTableWidgetItem(v))

        # Apps
        self.apps_table.setRowCount(len(snapshot.top_apps))
        for r, a in enumerate(snapshot.top_apps):
            vals = [
                f"#{a.rank}",
                a.app_name,
                a.category,
                format_duration(a.active_seconds),
                format_duration(a.idle_seconds),
                format_duration(a.total_seconds),
                f"{a.percentage:.1f}%",
            ]
            for c, v in enumerate(vals):
                self.apps_table.setItem(r, c, QTableWidgetItem(v))

        # Web Apps & Sites
        self.web_apps_table.setRowCount(len(snapshot.web_apps))
        for r, w in enumerate(snapshot.web_apps):
            vals = [
                f"#{w.rank}",
                w.web_app,
                w.browser_name,
                w.category,
                format_duration(w.active_seconds),
                format_duration(w.idle_seconds),
                format_duration(w.total_seconds),
            ]
            for c, v in enumerate(vals):
                self.web_apps_table.setItem(r, c, QTableWidgetItem(v))

        # Browsers
        self.browsers_table.setRowCount(len(snapshot.browser_pages))
        for r, p in enumerate(snapshot.browser_pages):
            vals = [
                f"#{p['rank']}",
                p["browser_name"],
                p["page_title"],
                format_duration(p["active_seconds"]),
                format_duration(p["idle_seconds"]),
                format_duration(p["total_seconds"]),
            ]
            for c, v in enumerate(vals):
                self.browsers_table.setItem(r, c, QTableWidgetItem(v))

        # Sessions
        self.sessions_table.setRowCount(len(snapshot.sessions))
        for r, s in enumerate(snapshot.sessions):
            vals = [
                str(s.id),
                s.status.value.replace("_", " ").title(),
                s.checkin_at.strftime("%Y-%m-%d %H:%M:%S"),
                s.checkout_at.strftime("%Y-%m-%d %H:%M:%S") if s.checkout_at else "Active",
                format_duration(s.active_seconds),
                format_duration(s.idle_seconds),
                format_duration(s.break_seconds),
            ]
            for c, v in enumerate(vals):
                self.sessions_table.setItem(r, c, QTableWidgetItem(v))

    def _export(self, fmt: str) -> None:
        if self._snapshot is None or self._user is None:
            return
        tf = self._snapshot.timeframe.value
        default_name = f"pulse_tracker_{tf}_report.{fmt}"
        filters = {
            "xlsx": "Excel Workbook (*.xlsx)",
            "csv": "CSV File (*.csv)",
            "pdf": "PDF Report (*.pdf)",
            "json": "JSON File (*.json)",
        }
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            f"Download {self._snapshot.timeframe.label} Report",
            str(Path.home() / default_name),
            filters[fmt],
        )
        if not chosen:
            return

        out_path = Path(chosen)
        if out_path.suffix.lower() != f".{fmt}":
            out_path = out_path.with_suffix(f".{fmt}")

        if fmt == "xlsx":
            export_excel(self._snapshot, self._user, out_path)
        elif fmt == "csv":
            export_csv(self._snapshot, self._user, out_path)
        elif fmt == "pdf":
            export_pdf(self._snapshot, self._user, out_path)
        else:
            export_json(self._snapshot, self._user, out_path)

        QMessageBox.information(
            self,
            "Report Downloaded",
            f"Saved {self._snapshot.timeframe.label} tracking report to:\n{out_path}",
        )
