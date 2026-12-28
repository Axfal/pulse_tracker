"""Most Used Apps (ranked #1, #2, ...) and Browser Activity detailed analytics view."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.core.analytics import format_duration
from pulse_tracker.core.models import DashboardSnapshot, Timeframe
from pulse_tracker.ui.widgets.cards import TimeframeSelector


class AppsAndBrowsersView(QWidget):
    """Detailed view for ranked app usage and browser active/idle breakdown."""

    timeframe_changed = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._snapshot: DashboardSnapshot | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(14)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title = QLabel("Most Used Apps & Browsers")
        title.setObjectName("PageTitle")
        title_col.addWidget(title)
        sub = QLabel("Number-wise ranking of active time, idle time, and browser tab activity")
        sub.setObjectName("MutedLabel")
        title_col.addWidget(sub)
        header.addLayout(title_col, 1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter by app, browser, or tab...")
        self.search_input.setFixedWidth(250)
        self.search_input.textChanged.connect(self._apply_filter)
        header.addWidget(self.search_input)

        self.timeframe_bar = TimeframeSelector(Timeframe.DAILY)
        self.timeframe_bar.timeframe_changed.connect(self.timeframe_changed.emit)
        header.addWidget(self.timeframe_bar)
        root.addLayout(header)

        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 16)

        self.tabs = QTabWidget()
        self.apps_table = self._make_table(
            ["Rank #", "Application", "Category", "Browser", "Active Time", "Idle Time", "Total Time", "Share %"]
        )
        self.browsers_table = self._make_table(
            ["Rank #", "Browser", "Active Time", "Idle Time", "Total Time", "Share %", "Top Pages / Tabs"]
        )
        self.web_apps_table = self._make_table(
            ["Rank #", "Web App / Site", "Browser", "Category", "Active Time", "Idle Time", "Total Time", "Share %"]
        )
        self.pages_table = self._make_table(
            ["Rank #", "Browser", "Web App", "Page / Tab Title", "Active Time", "Idle Time", "Total Time"]
        )

        self.tabs.addTab(self.apps_table, "Most Used Apps (Ranked)")
        self.tabs.addTab(self.browsers_table, "Browser Apps Summary")
        self.tabs.addTab(self.web_apps_table, "Web Apps & Sites")
        self.tabs.addTab(self.pages_table, "Browser Tabs & Titles")
        c_lay.addWidget(self.tabs)
        root.addWidget(card, 1)

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tbl.verticalHeader().setVisible(False)
        hdr = tbl.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        return tbl

    def render_snapshot(self, snapshot: DashboardSnapshot) -> None:
        self._snapshot = snapshot
        self.timeframe_bar.set_timeframe(snapshot.timeframe, emit=False)
        self._apply_filter()

    def _apply_filter(self) -> None:
        if self._snapshot is None:
            return
        q = self.search_input.text().strip().lower()

        # 1. Apps
        apps = [
            a for a in self._snapshot.top_apps
            if not q or q in a.app_name.lower() or q in a.category.lower()
        ]
        self.apps_table.setRowCount(len(apps))
        for r, a in enumerate(apps):
            vals = [
                f"#{a.rank}",
                a.app_name,
                a.category,
                "Yes" if a.is_browser else "No",
                format_duration(a.active_seconds),
                format_duration(a.idle_seconds),
                format_duration(a.total_seconds),
                f"{a.percentage:.1f}%",
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c == 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.apps_table.setItem(r, c, item)

        # 2. Browser Apps
        browsers = [
            b for b in self._snapshot.browser_apps
            if not q or q in b.browser_name.lower() or any(q in t.lower() for t, _ in b.top_pages)
        ]
        self.browsers_table.setRowCount(len(browsers))
        for r, b in enumerate(browsers):
            top_pages = ", ".join(f"{t[:32]} ({format_duration(s, False)})" for t, s in b.top_pages[:3])
            vals = [
                f"#{b.rank}",
                b.browser_name,
                format_duration(b.active_seconds),
                format_duration(b.idle_seconds),
                format_duration(b.total_seconds),
                f"{b.percentage:.1f}%",
                top_pages or "—",
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c == 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.browsers_table.setItem(r, c, item)

        # 3. Web Apps & Sites (LinkedIn, GitHub, etc.)
        web_apps = [
            w for w in self._snapshot.web_apps
            if not q or q in w.web_app.lower() or q in w.browser_name.lower() or q in w.category.lower()
        ]
        self.web_apps_table.setRowCount(len(web_apps))
        for r, w in enumerate(web_apps):
            vals = [
                f"#{w.rank}",
                w.web_app,
                w.browser_name,
                w.category,
                format_duration(w.active_seconds),
                format_duration(w.idle_seconds),
                format_duration(w.total_seconds),
                f"{w.percentage:.1f}%",
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c == 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.web_apps_table.setItem(r, c, item)

        # 4. Browser Pages
        pages = [
            p for p in self._snapshot.browser_pages
            if not q or q in p["browser_name"].lower() or q in p["page_title"].lower() or q in p.get("web_app", "").lower()
        ]
        self.pages_table.setRowCount(len(pages))
        for r, p in enumerate(pages):
            vals = [
                f"#{p['rank']}",
                p["browser_name"],
                p.get("web_app", ""),
                p["page_title"],
                format_duration(p["active_seconds"]),
                format_duration(p["idle_seconds"]),
                format_duration(p["total_seconds"]),
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c == 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.pages_table.setItem(r, c, item)
