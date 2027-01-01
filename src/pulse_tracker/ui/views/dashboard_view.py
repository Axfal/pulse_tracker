"""Main Dashboard view with Check-In/Break/Check-Out, charts, ranked apps, browsers, and screenshots."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import PALETTE
from pulse_tracker.core.analytics import format_duration
from pulse_tracker.core.database import utc_now
from pulse_tracker.core.models import DashboardSnapshot, SessionStatus, Timeframe
from pulse_tracker.tracking.monitor_service import ActivityMonitorService
from pulse_tracker.tracking.screenshot import ScreenshotVault
from pulse_tracker.ui.brand import get_vector_icon
from pulse_tracker.ui.widgets.cards import KpiCard, RankedAppRow, TimeframeSelector
from pulse_tracker.ui.widgets.charts import ActivityChartWidget, DonutBreakdownWidget


class DashboardView(QWidget):
    """Primary dashboard displaying live tracking controls and timeframe analytics."""

    timeframe_changed = Signal(object)
    navigate_requested = Signal(str)  # "apps", "browsers", "screenshots", "reports"
    screenshot_clicked = Signal(object)  # ScreenshotRecord
    checkout_requested = Signal()
    ticket_requested = Signal()

    def __init__(
        self,
        monitor: ActivityMonitorService,
        vault: ScreenshotVault,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.monitor = monitor
        self.vault = vault
        self._vault_key: bytes | None = None
        self._last_snapshot: DashboardSnapshot | None = None
        self._build_ui()

    def set_vault_key(self, vault_key: bytes | None) -> None:
        self._vault_key = vault_key

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        container = QWidget()
        scroll.setWidget(container)

        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(18)

        # Header + Timeframe switcher
        header = QHBoxLayout()
        header.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.greeting_lbl = QLabel("Activity Dashboard")
        self.greeting_lbl.setObjectName("PageTitle")
        title_col.addWidget(self.greeting_lbl)
        self.range_sub_lbl = QLabel("Real-time local desktop activity & productivity summary")
        self.range_sub_lbl.setObjectName("MutedLabel")
        title_col.addWidget(self.range_sub_lbl)
        header.addLayout(title_col, 1)

        self.timeframe_bar = TimeframeSelector(Timeframe.DAILY)
        self.timeframe_bar.timeframe_changed.connect(self.timeframe_changed.emit)
        header.addWidget(self.timeframe_bar)

        btn_export = QPushButton("Download Table")
        btn_export.setIcon(get_vector_icon("download", PALETTE["teal_dark"], 16))
        btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export.clicked.connect(lambda: self.navigate_requested.emit("reports"))
        header.addWidget(btn_export)

        btn_ticket = QPushButton("Work Ticket")
        btn_ticket.setIcon(get_vector_icon("table", PALETTE["teal_dark"], 16))
        btn_ticket.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ticket.setToolTip("View today's consolidated manager work ticket")
        btn_ticket.clicked.connect(self.ticket_requested.emit)
        header.addWidget(btn_ticket)
        root.addLayout(header)

        # Shift / Check-In Control Banner
        banner = QFrame()
        banner.setObjectName("HeroBanner")
        b_lay = QHBoxLayout(banner)
        b_lay.setContentsMargins(20, 16, 20, 16)
        b_lay.setSpacing(18)

        status_col = QVBoxLayout()
        status_col.setSpacing(6)
        status_top = QHBoxLayout()
        status_top.setSpacing(10)
        self.status_badge = QLabel("● CHECKED OUT")
        self.status_badge.setStyleSheet(
            f"background-color: {PALETTE['status_idle_bg']}; color: {PALETTE['status_idle']}; "
            "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 11.5px;"
        )
        status_top.addWidget(self.status_badge)

        self.current_app_pill = QLabel("Press Check In to begin tracking")
        self.current_app_pill.setObjectName("MintPill")
        status_top.addWidget(self.current_app_pill)
        status_top.addStretch(1)
        status_col.addLayout(status_top)

        self.shift_meta_lbl = QLabel(
            "Random encrypted screenshots & active/idle app tracking start automatically on Check In."
        )
        self.shift_meta_lbl.setObjectName("MutedLabel")
        status_col.addWidget(self.shift_meta_lbl)
        b_lay.addLayout(status_col, 1)

        timer_col = QVBoxLayout()
        timer_col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        timer_lbl_title = QLabel("Current Shift Active")
        timer_lbl_title.setObjectName("MutedLabel")
        timer_lbl_title.setAlignment(Qt.AlignmentFlag.AlignRight)
        timer_col.addWidget(timer_lbl_title)
        self.live_timer_lbl = QLabel("00:00:00")
        self.live_timer_lbl.setObjectName("MonoTimer")
        self.live_timer_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        timer_col.addWidget(self.live_timer_lbl)
        b_lay.addLayout(timer_col)

        # Action Buttons
        btn_col = QHBoxLayout()
        btn_col.setSpacing(8)
        self.btn_checkin = QPushButton("Check In")
        self.btn_checkin.setObjectName("PrimaryBtn")
        self.btn_checkin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_checkin.setIcon(get_vector_icon("play", "#FFFFFF", 15))
        self.btn_checkin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_checkin.clicked.connect(self.monitor.check_in)

        self.btn_break = QPushButton("Take Break")
        self.btn_break.setObjectName("BreakBtn")
        self.btn_break.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_break.setIcon(get_vector_icon("pause", "#92400E", 15))
        self.btn_break.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_break.clicked.connect(self.monitor.toggle_break)

        self.btn_checkout = QPushButton("Check Out")
        self.btn_checkout.setObjectName("DangerBtn")
        self.btn_checkout.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_checkout.setIcon(get_vector_icon("stop", PALETTE["status_danger"], 15))
        self.btn_checkout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_checkout.clicked.connect(self.checkout_requested.emit)

        btn_col.addWidget(self.btn_checkin)
        btn_col.addWidget(self.btn_break)
        btn_col.addWidget(self.btn_checkout)
        b_lay.addLayout(btn_col)
        root.addWidget(banner)

        # 4 KPI Cards Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(14)
        self.card_active = KpiCard(
            "Active Time", "0s", "Productive foreground time",
            "play", PALETTE["teal_primary"], PALETTE["mint_soft"]
        )
        self.card_idle = KpiCard(
            "Idle Time", "0s", "Away / inactive duration",
            "lock", PALETTE["status_idle"], PALETTE["status_idle_bg"]
        )
        self.card_break = KpiCard(
            "Break Time", "0s", "Logged rest intervals",
            "pause", PALETTE["status_break"], PALETTE["status_break_bg"]
        )
        self.card_focus = KpiCard(
            "Focus & Shots", "0%", "0 random screenshots",
            "camera", PALETTE["teal_dark"], PALETTE["mint_soft"]
        )
        for c in (self.card_active, self.card_idle, self.card_break, self.card_focus):
            kpi_row.addWidget(c, 1)
        root.addLayout(kpi_row)

        # Charts Row (Activity Timeline + Donut Focus Ring)
        charts_row = QHBoxLayout()
        charts_row.setSpacing(14)

        chart_card = QFrame()
        chart_card.setObjectName("Card")
        cc_lay = QVBoxLayout(chart_card)
        cc_lay.setContentsMargins(18, 16, 18, 16)
        cc_lay.setSpacing(8)
        self.chart_title_lbl = QLabel("Activity Timeline")
        self.chart_title_lbl.setObjectName("SectionTitle")
        cc_lay.addWidget(self.chart_title_lbl)
        self.activity_chart = ActivityChartWidget()
        cc_lay.addWidget(self.activity_chart, 1)
        charts_row.addWidget(chart_card, 2)

        donut_card = QFrame()
        donut_card.setObjectName("Card")
        dc_lay = QVBoxLayout(donut_card)
        dc_lay.setContentsMargins(18, 16, 18, 16)
        dc_lay.setSpacing(10)
        d_title = QLabel("Time Distribution")
        d_title.setObjectName("SectionTitle")
        dc_lay.addWidget(d_title)
        self.donut_chart = DonutBreakdownWidget()
        self.donut_chart.setFixedHeight(190)
        dc_lay.addWidget(self.donut_chart)
        self.donut_legend_lbl = QLabel("Active: 0s  •  Idle: 0s  •  Break: 0s")
        self.donut_legend_lbl.setObjectName("MutedLabel")
        self.donut_legend_lbl.setWordWrap(True)
        self.donut_legend_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dc_lay.addWidget(self.donut_legend_lbl)
        dc_lay.addStretch(1)
        charts_row.addWidget(donut_card, 1)
        root.addLayout(charts_row)

        # Bottom Analytics Row: Most Used Apps + Browser Activity
        mid_row = QHBoxLayout()
        mid_row.setSpacing(14)

        # Most Used Apps Card
        apps_card = QFrame()
        apps_card.setObjectName("Card")
        apps_card.setMinimumHeight(260)
        ac_lay = QVBoxLayout(apps_card)
        ac_lay.setContentsMargins(18, 16, 18, 16)
        ac_lay.setSpacing(10)
        ac_head = QHBoxLayout()
        ac_title = QLabel("Most Used Apps (Ranked)")
        ac_title.setObjectName("SectionTitle")
        ac_head.addWidget(ac_title, 1)
        btn_all_apps = QPushButton("View All")
        btn_all_apps.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_all_apps.clicked.connect(lambda: self.navigate_requested.emit("apps"))
        ac_head.addWidget(btn_all_apps)
        ac_lay.addLayout(ac_head)
        self.apps_list_layout = QVBoxLayout()
        self.apps_list_layout.setSpacing(4)
        ac_lay.addLayout(self.apps_list_layout)
        ac_lay.addStretch(1)
        mid_row.addWidget(apps_card, 1)

        # Browser Apps & Active/Idle Time Card
        br_card = QFrame()
        br_card.setObjectName("Card")
        br_card.setMinimumHeight(260)
        br_lay = QVBoxLayout(br_card)
        br_lay.setContentsMargins(18, 16, 18, 16)
        br_lay.setSpacing(10)
        br_head = QHBoxLayout()
        br_title = QLabel("Browser Apps & Web Time")
        br_title.setObjectName("SectionTitle")
        br_head.addWidget(br_title, 1)
        btn_all_br = QPushButton("Details")
        btn_all_br.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_all_br.clicked.connect(lambda: self.navigate_requested.emit("apps"))
        br_head.addWidget(btn_all_br)
        br_lay.addLayout(br_head)
        self.browsers_list_layout = QVBoxLayout()
        self.browsers_list_layout.setSpacing(8)
        br_lay.addLayout(self.browsers_list_layout)
        br_lay.addStretch(1)
        mid_row.addWidget(br_card, 1)
        root.addLayout(mid_row)

        # Recent Random Screenshots Strip
        shots_card = QFrame()
        shots_card.setObjectName("Card")
        sc_lay = QVBoxLayout(shots_card)
        sc_lay.setContentsMargins(18, 16, 18, 16)
        sc_lay.setSpacing(10)
        sc_head = QHBoxLayout()
        sc_title = QLabel("Recent Random Screenshots")
        sc_title.setObjectName("SectionTitle")
        sc_head.addWidget(sc_title, 1)
        btn_all_shots = QPushButton("Open Gallery")
        btn_all_shots.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_all_shots.clicked.connect(lambda: self.navigate_requested.emit("screenshots"))
        sc_head.addWidget(btn_all_shots)
        sc_lay.addLayout(sc_head)

        self.shots_row_layout = QHBoxLayout()
        self.shots_row_layout.setSpacing(12)
        sc_lay.addLayout(self.shots_row_layout)
        root.addWidget(shots_card)

        self.update_live_controls()

    def set_user_greeting(self, full_name: str) -> None:
        self.greeting_lbl.setText(f"Welcome back, {full_name}")

    def update_live_controls(self) -> None:
        """Refresh Check-In/Break/Check-Out buttons and live shift clock."""
        sess = self.monitor.current_session
        if sess is None or sess.status == SessionStatus.CHECKED_OUT:
            self.status_badge.setText("● CHECKED OUT")
            self.status_badge.setStyleSheet(
                f"background-color: {PALETTE['status_idle_bg']}; color: {PALETTE['status_idle']}; "
                "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 11.5px;"
            )
            self.current_app_pill.setText("Not tracking • Ready to Check In")
            self.shift_meta_lbl.setText(
                "Click Check In to start your shift, active/idle app tracking, and random screenshots."
            )
            self.live_timer_lbl.setText("00:00:00")
            self.btn_checkin.setVisible(True)
            self.btn_break.setVisible(False)
            self.btn_checkout.setVisible(False)
            return

        if sess.status == SessionStatus.ON_BREAK:
            self.status_badge.setText("● ON BREAK")
            self.status_badge.setStyleSheet(
                f"background-color: {PALETTE['status_break_bg']}; color: {PALETTE['status_break']}; "
                "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 11.5px;"
            )
            self.current_app_pill.setText("Tracking paused during break")
            brk_sec = int(self.monitor.live_break_seconds())
            h, r = divmod(brk_sec, 3600)
            m, s = divmod(r, 60)
            self.live_timer_lbl.setText(f"{h:02d}:{m:02d}:{s:02d}")
            self.shift_meta_lbl.setText(
                f"Checked in at {sess.checkin_at.strftime('%H:%M')} • Currently on break"
            )
            self.btn_checkin.setVisible(False)
            self.btn_break.setVisible(True)
            self.btn_break.setText("Resume Work")
            self.btn_break.setIcon(get_vector_icon("play", "#92400E", 15))
            self.btn_checkout.setVisible(True)
            return

        # CHECKED IN
        is_idle = self.monitor.is_idle
        win = self.monitor.current_window
        if is_idle:
            self.status_badge.setText("● CHECKED IN (IDLE)")
            self.status_badge.setStyleSheet(
                f"background-color: {PALETTE['status_idle_bg']}; color: {PALETTE['status_idle']}; "
                "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 11.5px;"
            )
        else:
            self.status_badge.setText("● CHECKED IN • LIVE")
            self.status_badge.setStyleSheet(
                f"background-color: {PALETTE['mint_bubble']}; color: {PALETTE['teal_dark']}; "
                "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 11.5px;"
            )

        if win.is_browser and win.page_title:
            web_lbl = f"{win.web_app} in {win.browser_name}" if win.web_app else win.browser_name
            self.current_app_pill.setText(f"Browser: {web_lbl} — {win.page_title[:36]}")
        else:
            self.current_app_pill.setText(f"Active App: {win.app_name}")

        first_in = self.monitor.db.get_first_checkin_today(sess.user_id) or sess.checkin_at
        os_idle = int(self.monitor.current_os_idle_seconds)
        idle_thresh = int(
            (self.monitor._auth.user.settings.get("idle_threshold_seconds", 120))
            if self.monitor._auth
            else 120
        )
        next_shot = self.monitor.next_screenshot_at
        if next_shot and self.monitor._auth:
            min_m = max(1, int(self.monitor._auth.user.settings.get("screenshot_min_minutes", 1)))
            max_m = max(min_m, int(self.monitor._auth.user.settings.get("screenshot_max_minutes", 10)))
            shot_note = f"Random screenshots active ({min_m}–{max_m}m)"
        elif next_shot:
            shot_note = "Random screenshots active (1–10m)"
        else:
            shot_note = "Screenshots paused"
        idle_note = (
            f" • Idle {format_duration(sess.idle_seconds, False)} (away {os_idle}s/{idle_thresh}s)"
            if os_idle >= 5 or sess.idle_seconds > 0
            else ""
        )
        self.shift_meta_lbl.setText(
            f"First Check-In today: {first_in.strftime('%I:%M %p')} • {shot_note}{idle_note}"
        )

        active_sec = int(sess.active_seconds)
        h, r = divmod(active_sec, 3600)
        m, s = divmod(r, 60)
        self.live_timer_lbl.setText(f"{h:02d}:{m:02d}:{s:02d}")

        self.btn_checkin.setVisible(False)
        self.btn_break.setVisible(True)
        self.btn_break.setText("Take Break")
        self.btn_break.setIcon(get_vector_icon("pause", "#92400E", 15))
        self.btn_checkout.setVisible(True)

    def render_snapshot(self, snapshot: DashboardSnapshot) -> None:
        """Update KPI cards, charts, ranked apps, browser cards, and screenshot thumbnails."""
        self._last_snapshot = snapshot
        self.timeframe_bar.set_timeframe(snapshot.timeframe, emit=False)

        self.range_sub_lbl.setText(
            f"{snapshot.timeframe.label} view  •  "
            f"{snapshot.range_start.strftime('%b %d, %Y')} – {snapshot.range_end.strftime('%b %d, %Y')}"
        )
        self.chart_title_lbl.setText(f"Activity Timeline ({snapshot.timeframe.label})")

        self.card_active.set_data(
            format_duration(snapshot.total_active_seconds),
            f"Across {snapshot.total_sessions} shift(s)",
        )
        self.card_idle.set_data(
            format_duration(snapshot.total_idle_seconds),
            "Detected away from keyboard/mouse",
        )
        self.card_break.set_data(
            format_duration(snapshot.total_break_seconds),
            "Recorded break intervals",
        )
        self.card_focus.set_data(
            f"{snapshot.focus_score:.1f}%",
            f"{snapshot.screenshot_count} random screenshot(s)",
        )

        self.activity_chart.set_buckets(snapshot.buckets)
        self.donut_chart.set_values(
            snapshot.total_active_seconds,
            snapshot.total_idle_seconds,
            snapshot.total_break_seconds,
        )
        self.donut_legend_lbl.setText(
            f"Active: {format_duration(snapshot.total_active_seconds, False)}  •  "
            f"Idle: {format_duration(snapshot.total_idle_seconds, False)}  •  "
            f"Break: {format_duration(snapshot.total_break_seconds, False)}"
        )

        self._populate_top_apps(snapshot)
        self._populate_browsers(snapshot)
        self._populate_recent_screenshots(snapshot)

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                DashboardView._clear_layout(item.layout())

    def _populate_top_apps(self, snapshot: DashboardSnapshot) -> None:
        self._clear_layout(self.apps_list_layout)
        if not snapshot.top_apps:
            empty = QLabel("No application usage recorded in this period.")
            empty.setObjectName("MutedLabel")
            self.apps_list_layout.addWidget(empty)
            return
        for app in snapshot.top_apps[:6]:
            self.apps_list_layout.addWidget(RankedAppRow(app))

    def _populate_browsers(self, snapshot: DashboardSnapshot) -> None:
        self._clear_layout(self.browsers_list_layout)
        if not snapshot.browser_apps and not snapshot.web_apps:
            empty = QLabel("No browser activity recorded in this period.")
            empty.setObjectName("MutedLabel")
            self.browsers_list_layout.addWidget(empty)
            return

        for br in snapshot.browser_apps[:3]:
            box = QFrame()
            box.setObjectName("BrowserItemBox")
            box.setStyleSheet(
                f"#BrowserItemBox {{ background-color: {PALETTE['bg_subtle']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 10px; }}"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(4)

            top = QHBoxLayout()
            name = QLabel(f"#{br.rank}  {br.browser_name}")
            name.setStyleSheet("font-weight: 700; font-size: 13px;")
            top.addWidget(name, 1)

            times = QLabel(
                f"Active: {format_duration(br.active_seconds, False)}  |  "
                f"Idle: {format_duration(br.idle_seconds, False)}"
            )
            times.setStyleSheet(f"color: {PALETTE['teal_dark']}; font-weight: 600; font-size: 12px;")
            top.addWidget(times)
            bl.addLayout(top)

            if br.top_pages:
                pages_str = " • ".join(p[0][:30] for p in br.top_pages[:3])
                pg_lbl = QLabel(f"Top tabs: {pages_str}")
                pg_lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11.5px;")
                pg_lbl.setWordWrap(True)
                bl.addWidget(pg_lbl)

            self.browsers_list_layout.addWidget(box)

        if snapshot.web_apps:
            wa_hdr = QLabel("Top Web Apps & Sites (LinkedIn, GitHub, etc.)")
            wa_hdr.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-weight: 700; font-size: 12px; margin-top: 4px;")
            self.browsers_list_layout.addWidget(wa_hdr)
            for wa in snapshot.web_apps[:4]:
                row_lbl = QLabel(
                    f"#{wa.rank}  <b>{wa.web_app}</b> ({wa.browser_name}) — "
                    f"Active {format_duration(wa.active_seconds, False)} | "
                    f"Idle {format_duration(wa.idle_seconds, False)}"
                )
                row_lbl.setStyleSheet("font-size: 12px;")
                self.browsers_list_layout.addWidget(row_lbl)

    def _populate_recent_screenshots(self, snapshot: DashboardSnapshot) -> None:
        self._clear_layout(self.shots_row_layout)
        shots = snapshot.recent_screenshots[:4]
        if not shots:
            empty = QLabel("No screenshots captured in this period yet.")
            empty.setObjectName("MutedLabel")
            self.shots_row_layout.addWidget(empty)
            self.shots_row_layout.addStretch(1)
            return

        for rec in shots:
            card = QFrame()
            card.setFixedWidth(210)
            card.setStyleSheet(
                f"background-color: {PALETTE['bg_subtle']}; border: 1px solid {PALETTE['border']}; "
                "border-radius: 10px;"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 8)
            cl.setSpacing(6)

            thumb = QLabel()
            thumb.setFixedSize(192, 108)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet("background-color: #E2E8EE; border-radius: 6px;")

            raw = self.vault.load_image_bytes(rec, self._vault_key)
            if raw:
                pm = QPixmap()
                pm.loadFromData(raw)
                thumb.setPixmap(
                    pm.scaled(
                        192, 108,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                thumb.setText("Encrypted")
            cl.addWidget(thumb)

            cap_lbl = QLabel(f"{rec.captured_at.strftime('%H:%M:%S')} • {rec.app_name[:18]}")
            cap_lbl.setStyleSheet("font-weight: 600; font-size: 11.5px;")
            cl.addWidget(cap_lbl)

            view_btn = QPushButton("Preview")
            view_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            view_btn.clicked.connect(lambda _=False, r=rec: self.screenshot_clicked.emit(r))
            cl.addWidget(view_btn)
            self.shots_row_layout.addWidget(card)

        self.shots_row_layout.addStretch(1)
