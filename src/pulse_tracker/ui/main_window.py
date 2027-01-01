"""Main Pulse Tracker desktop application window, sidebar navigation, lock screen, and system tray."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import APP_NAME, APP_VERSION, PALETTE, get_data_dir
from pulse_tracker.core.analytics import (
    compute_dashboard_snapshot,
    format_duration,
    generate_daily_work_ticket,
)
from pulse_tracker.core.auth import AuthService, AuthSession
from pulse_tracker.core.database import DatabaseManager
from pulse_tracker.core.models import SessionStatus, Timeframe
from pulse_tracker.core.sync_service import SyncService
from pulse_tracker.tracking.monitor_service import ActivityMonitorService
from pulse_tracker.tracking.screenshot import ScreenshotVault, check_os_screenshot_permission
from pulse_tracker.ui.brand import get_logo_icon, get_logo_pixmap, get_vector_icon
from pulse_tracker.ui.views.apps_view import AppsAndBrowsersView
from pulse_tracker.ui.views.auth_view import AuthView
from pulse_tracker.ui.views.dashboard_view import DashboardView
from pulse_tracker.ui.views.dialogs import (
    ConfirmModalDialog,
    DailyWorkTicketDialog,
    ScreenshotPermissionDialog,
    _center_on_parent_or_screen,
)
from pulse_tracker.ui.views.reports_view import ReportsView
from pulse_tracker.ui.views.screenshots_view import ScreenshotsView
from pulse_tracker.ui.views.settings_view import SettingsView


class LockScreenDialog(QDialog):
    """Modal local lock dialog requiring user password to resume viewing Pulse Tracker."""

    def __init__(
        self,
        auth_service: AuthService,
        session: AuthSession,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.auth_service = auth_service
        self.session = session
        self.setWindowTitle(f"{APP_NAME} — Locked")
        self.setModal(True)
        self.setFixedSize(420, 290)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowCloseButtonHint)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(12)

        logo = QLabel()
        logo.setPixmap(get_logo_pixmap(52))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(logo)

        title = QLabel(f"Session Locked ({session.user.full_name})")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        lay.addWidget(title)

        sub = QLabel("Enter your local password to unlock Pulse Tracker.")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setObjectName("MutedLabel")
        lay.addWidget(sub)

        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_edit.setPlaceholderText("Password")
        self.pw_edit.setMinimumHeight(40)
        self.pw_edit.returnPressed.connect(self._unlock)
        lay.addWidget(self.pw_edit)

        self.err_lbl = QLabel()
        self.err_lbl.setStyleSheet(f"color: {PALETTE['status_danger']}; font-weight: 600;")
        self.err_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.err_lbl.setVisible(False)
        lay.addWidget(self.err_lbl)

        btn = QPushButton("Unlock")
        btn.setObjectName("PrimaryBtn")
        btn.setMinimumHeight(40)
        btn.clicked.connect(self._unlock)
        lay.addWidget(btn)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _center_on_parent_or_screen(self)

    def _unlock(self) -> None:
        if self.auth_service.verify_unlock(self.session, self.pw_edit.text()):
            self.accept()
            return
        self.err_lbl.setText("Incorrect password. Try again.")
        self.err_lbl.setVisible(True)
        self.pw_edit.clear()
        self.pw_edit.setFocus()


class MainWindow(QMainWindow):
    """Top-level Pulse Tracker desktop application window."""

    def __init__(
        self,
        db: DatabaseManager | None = None,
        data_dir=None,
        enable_tray: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.data_dir = get_data_dir(data_dir)
        self.db = db or DatabaseManager(self.data_dir / "pulse_tracker.db")
        self.auth_service = AuthService(self.db)
        self.vault = ScreenshotVault(self.data_dir / "screenshots")
        self.sync_service = SyncService(self.db, self.vault, parent=self)
        self.monitor = ActivityMonitorService(
            db=self.db,
            vault=self.vault,
            own_title_provider=lambda: self.windowTitle(),
            parent=self,
        )

        self._auth: AuthSession | None = None
        self._current_timeframe = Timeframe.DAILY
        self._nav_buttons: dict[str, QPushButton] = {}
        self._force_quit = False

        self.setWindowTitle(f"{APP_NAME} — Local Productivity & Activity Suite")
        self.setWindowIcon(get_logo_icon())
        self.resize(1280, 820)
        self.setMinimumSize(1020, 680)

        self._build_ui()
        self._connect_signals()

        self._tray: QSystemTrayIcon | None = None
        if enable_tray and QSystemTrayIcon.isSystemTrayAvailable():
            self._setup_tray()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(5000)
        self._refresh_timer.timeout.connect(self.refresh_analytics)

        self._telemetry_tick_counter = 0
        QTimer.singleShot(0, self._restore_session_on_startup)

    def _build_ui(self) -> None:
        self.root_stack = QStackedWidget()
        self.setCentralWidget(self.root_stack)

        # Page 0: Auth
        self.auth_view = AuthView(self.auth_service)
        self.root_stack.addWidget(self.auth_view)

        # Page 1: Authenticated Workspace
        workspace = QWidget()
        ws_lay = QHBoxLayout(workspace)
        ws_lay.setContentsMargins(0, 0, 0, 0)
        ws_lay.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(244)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(16, 20, 16, 18)
        sb.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(get_logo_pixmap(38))
        brand_row.addWidget(logo)
        b_col = QVBoxLayout()
        b_col.setSpacing(0)
        b_name = QLabel(APP_NAME)
        b_name.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {PALETTE['teal_dark']};")
        b_ver = QLabel(f"v{APP_VERSION} • Local")
        b_ver.setStyleSheet(f"font-size: 11px; color: {PALETTE['text_muted']}; font-weight: 600;")
        b_col.addWidget(b_name)
        b_col.addWidget(b_ver)
        brand_row.addLayout(b_col, 1)
        sb.addLayout(brand_row)
        sb.addSpacing(16)

        nav_items = [
            ("dashboard", "Dashboard", "dashboard"),
            ("apps", "Apps && Browsers", "browser"),
            ("screenshots", "Screenshots", "camera"),
            ("reports", "Data Tables && Export", "table"),
            ("settings", "Settings && Security", "settings"),
        ]
        for key, label, icon_name in nav_items:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavBtn")
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setIcon(get_vector_icon(icon_name, PALETTE["text_secondary"], 18))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.navigate_to(k))
            self._nav_buttons[key] = btn
            sb.addWidget(btn)

        sb.addStretch(1)

        # User Badge & Security Footer
        user_box = QFrame()
        user_box.setObjectName("UserBox")
        user_box.setStyleSheet(
            f"#UserBox {{ background-color: {PALETTE['bg_subtle']}; "
            f"border: 1px solid {PALETTE['border']}; border-radius: 12px; }}"
        )
        ub_lay = QVBoxLayout(user_box)
        ub_lay.setContentsMargins(12, 10, 12, 10)
        ub_lay.setSpacing(6)
        self.user_name_lbl = QLabel("Signed In")
        self.user_name_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.user_role_lbl = QLabel("@user")
        self.user_role_lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11.5px;")
        self.sync_status_lbl = QLabel("● Syncing...")
        self.sync_status_lbl.setStyleSheet(f"color: {PALETTE['teal_dark']}; font-size: 11px; font-weight: 700;")
        ub_lay.addWidget(self.user_name_lbl)
        ub_lay.addWidget(self.user_role_lbl)
        ub_lay.addWidget(self.sync_status_lbl)

        foot_btns = QHBoxLayout()
        foot_btns.setSpacing(6)
        btn_lock = QPushButton("Lock")
        btn_lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_lock.setIcon(get_vector_icon("lock", PALETTE["teal_dark"], 14))
        btn_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_lock.clicked.connect(self.lock_session)

        btn_out = QPushButton("Sign Out")
        btn_out.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_out.setIcon(get_vector_icon("logout", PALETTE["status_danger"], 14))
        btn_out.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_out.clicked.connect(self.sign_out)
        foot_btns.addWidget(btn_lock, 1)
        foot_btns.addWidget(btn_out, 1)
        ub_lay.addLayout(foot_btns)
        sb.addWidget(user_box)
        ws_lay.addWidget(sidebar)

        # Content Stack
        self.content_stack = QStackedWidget()
        self.dashboard_view = DashboardView(self.monitor, self.vault)
        self.apps_view = AppsAndBrowsersView()
        self.screenshots_view = ScreenshotsView(self.db, self.vault, self.monitor)
        self.reports_view = ReportsView()
        self.settings_view = SettingsView(self.db, self.auth_service)

        self._page_indices = {
            "dashboard": self.content_stack.addWidget(self.dashboard_view),
            "apps": self.content_stack.addWidget(self.apps_view),
            "screenshots": self.content_stack.addWidget(self.screenshots_view),
            "reports": self.content_stack.addWidget(self.reports_view),
            "settings": self.content_stack.addWidget(self.settings_view),
        }
        ws_lay.addWidget(self.content_stack, 1)
        self.root_stack.addWidget(workspace)

        self.root_stack.setCurrentIndex(0)

    def _connect_signals(self) -> None:
        self.auth_view.authenticated.connect(self._on_authenticated)

        self.monitor.session_changed.connect(self._on_session_changed)
        self.monitor.stats_tick.connect(self.dashboard_view.update_live_controls)
        self.monitor.activity_recorded.connect(self._on_activity_recorded)
        self.monitor.screenshot_taken.connect(self._on_screenshot_taken)
        self.monitor.auto_lock_requested.connect(self.lock_session)

        self.sync_service.sync_status_changed.connect(self._on_sync_status_changed)
        self.sync_service.policy_synced.connect(self._on_policy_synced)
        self.sync_service.auth_rejected.connect(self._on_sync_auth_rejected)

        for view in (
            self.dashboard_view,
            self.apps_view,
            self.screenshots_view,
            self.reports_view,
        ):
            view.timeframe_changed.connect(self.set_timeframe)

        self.dashboard_view.navigate_requested.connect(self.navigate_to)
        self.dashboard_view.screenshot_clicked.connect(self.screenshots_view.open_preview)
        self.dashboard_view.checkout_requested.connect(self.request_checkout_with_confirmation)
        self.dashboard_view.ticket_requested.connect(self.show_daily_ticket)
        self.screenshots_view.screenshots_modified.connect(self.refresh_analytics)
        self.settings_view.settings_saved.connect(self.monitor.refresh_settings)
        self.settings_view.profile_updated.connect(self._on_profile_updated)

    def _setup_tray(self) -> None:
        tray = QSystemTrayIcon(get_logo_icon(), self)
        tray.setToolTip(APP_NAME)
        menu = QMenu(self)

        act_show = QAction("Open Pulse Tracker", self)
        act_show.triggered.connect(self._restore_from_tray)
        menu.addAction(act_show)

        self.tray_act_checkin = QAction("Check In", self)
        self.tray_act_checkin.triggered.connect(self._tray_toggle_checkin)
        menu.addAction(self.tray_act_checkin)

        self.tray_act_break = QAction("Take Break", self)
        self.tray_act_break.triggered.connect(self.monitor.toggle_break)
        self.tray_act_break.setEnabled(False)
        menu.addAction(self.tray_act_break)

        menu.addSeparator()
        act_quit = QAction("Quit Pulse Tracker", self)
        act_quit.triggered.connect(self.quit_application)
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self._restore_from_tray()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        tray.show()
        self._tray = tray

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_toggle_checkin(self) -> None:
        if self._auth is None:
            self._restore_from_tray()
            return
        if self.monitor.current_session is None:
            self.monitor.check_in()
        else:
            self._restore_from_tray()
            self.request_checkout_with_confirmation()

    def _ensure_screenshot_permission(self) -> None:
        """Ask for screenshot permission on app open if never granted or if restricted."""
        if self._auth is None:
            return
        perm_status = self._auth.user.settings.get("screenshot_permission_status", "not_asked")
        os_ok, os_reason = check_os_screenshot_permission()
        if perm_status == "granted" and os_ok:
            return

        dlg = ScreenshotPermissionDialog(
            reason="" if os_ok else os_reason,
            parent=self,
        )
        accepted = dlg.exec() == QDialog.DialogCode.Accepted and dlg.granted
        new_status = "granted" if accepted else "denied"
        updated = self.db.update_user_settings(
            self._auth.user.id,
            {
                **self._auth.user.settings,
                "screenshot_permission_status": new_status,
                "screenshots_enabled": accepted,
            },
        )
        self._auth.user = updated
        self.settings_view.set_auth_session(self._auth)
        self.monitor.refresh_settings()

    def request_checkout_with_confirmation(self) -> None:
        """Confirm before checking out with live shift summary, then display the Daily Work Ticket."""
        if self._auth is None or self.monitor.current_session is None:
            return
        sess = self.monitor.current_session
        stats_rows = [
            ("Checked In At", sess.checkin_at.strftime("%I:%M:%S %p")),
            ("Active Work", format_duration(sess.active_seconds)),
            ("Idle Time", format_duration(sess.idle_seconds)),
            ("Break Time", format_duration(self.monitor.live_break_seconds())),
        ]
        confirm = ConfirmModalDialog(
            title="Confirm Check Out",
            message=(
                "Are you sure you want to end your current shift now?\n"
                "Pulse Tracker will finalize your attendance and generate your Daily Work Ticket."
            ),
            confirm_text="Yes, Check Out",
            cancel_text="Stay Checked In",
            danger=True,
            stats_rows=stats_rows,
            parent=self,
        )
        if confirm.exec() != QDialog.DialogCode.Accepted:
            return
        self.monitor.check_out()
        self.sync_service.enqueue_telemetry_snapshot(
            self.monitor.current_window, self.monitor.is_idle, flush_now=True
        )
        self.show_daily_ticket()

    def _restore_session_on_startup(self) -> None:
        session = self.auth_service.restore_persistent_session()
        if session is not None:
            self._on_authenticated(session)

    def _on_activity_recorded(self, win_info, is_idle: bool) -> None:
        self._telemetry_tick_counter += 1
        # Enqueue & sync telemetry snapshot every ~5 polls (~10s) for near-realtime Admin visibility
        if self._telemetry_tick_counter % 5 == 0:
            self.sync_service.enqueue_telemetry_snapshot(win_info, is_idle, flush_now=True)

    def _on_screenshot_taken(self, record) -> None:
        self.refresh_analytics()
        self.sync_service.enqueue_screenshot(record)

    def _on_sync_status_changed(self, is_online: bool, _pending: int, label: str) -> None:
        color = PALETTE["teal_dark"] if is_online else PALETTE["status_break"]
        self.sync_status_lbl.setText(f"● {label}")
        self.sync_status_lbl.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 700;")

    def _on_sync_auth_rejected(self, reason: str) -> None:
        self.sync_status_lbl.setText("● Auth Rejected")
        self.sync_status_lbl.setStyleSheet(
            f"color: {PALETTE['status_danger']}; font-size: 11px; font-weight: 700;"
        )
        self.sync_status_lbl.setToolTip(reason)

    def _on_policy_synced(self, policy: dict) -> None:
        if self._auth is None or not isinstance(policy, dict):
            return
        current = dict(self._auth.user.settings)
        merged = {**current, **policy}
        if merged == current:
            return
        updated = self.db.update_user_settings(self._auth.user.id, merged)
        self._auth.user = updated
        self.settings_view.set_auth_session(self._auth)
        self.monitor.refresh_settings()

    def show_daily_ticket(self) -> None:
        """Display the consolidated Daily Work Ticket for today."""
        if self._auth is None:
            return
        ticket = generate_daily_work_ticket(self.db, self._auth.user)
        dlg = DailyWorkTicketDialog(ticket, parent=self)
        dlg.exec()

    def _on_authenticated(self, session: AuthSession) -> None:
        self._auth = session
        self.user_name_lbl.setText(session.user.full_name)
        self.user_role_lbl.setText(f"@{session.user.username} • {session.user.role}")

        self.dashboard_view.set_user_greeting(session.user.full_name)
        self.dashboard_view.set_vault_key(session.vault_key)
        self.screenshots_view.set_context(session.user.id, session.vault_key)
        self.reports_view.set_user(session.user)
        self.settings_view.set_auth_session(session)

        self.monitor.attach_user(session)
        self.sync_service.attach_user(session)
        self.root_stack.setCurrentIndex(1)
        self.navigate_to("dashboard")
        self._refresh_timer.start()
        QTimer.singleShot(150, self._ensure_screenshot_permission)

    def _on_profile_updated(self, full_name: str) -> None:
        if self._auth:
            self.user_name_lbl.setText(full_name)
            self.user_role_lbl.setText(f"@{self._auth.user.username} • {self._auth.user.role}")
            self.dashboard_view.set_user_greeting(full_name)
            self.reports_view.set_user(self._auth.user)

    def _on_session_changed(self, session) -> None:
        self.dashboard_view.update_live_controls()
        self.refresh_analytics()
        if session is not None:
            self.sync_service.enqueue_telemetry_snapshot(
                self.monitor.current_window, self.monitor.is_idle, flush_now=True
            )
        if self._tray:
            if session is None:
                self.tray_act_checkin.setText("Check In")
                self.tray_act_break.setEnabled(False)
            elif session.status == SessionStatus.ON_BREAK:
                self.tray_act_checkin.setText("Check Out")
                self.tray_act_break.setEnabled(True)
                self.tray_act_break.setText("Resume Work")
            else:
                self.tray_act_checkin.setText("Check Out")
                self.tray_act_break.setEnabled(True)
                self.tray_act_break.setText("Take Break")

    def navigate_to(self, key: str) -> None:
        if key not in self._page_indices:
            return
        self.content_stack.setCurrentIndex(self._page_indices[key])
        for k, btn in self._nav_buttons.items():
            active = k == key
            btn.setProperty("active", active)
            icon_name = {
                "dashboard": "dashboard",
                "apps": "browser",
                "screenshots": "camera",
                "reports": "table",
                "settings": "settings",
            }[k]
            btn.setIcon(
                get_vector_icon(
                    icon_name,
                    PALETTE["teal_dark"] if active else PALETTE["text_secondary"],
                    18,
                )
            )
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.refresh_analytics()

    def set_timeframe(self, timeframe: Timeframe) -> None:
        self._current_timeframe = timeframe
        self.refresh_analytics()

    def refresh_analytics(self) -> None:
        if self._auth is None:
            return
        snap = compute_dashboard_snapshot(
            self.db, self._auth.user.id, self._current_timeframe
        )
        self.dashboard_view.render_snapshot(snap)
        self.apps_view.render_snapshot(snap)
        self.screenshots_view.render_snapshot(snap)
        self.reports_view.render_snapshot(snap)

    def lock_session(self) -> None:
        if self._auth is None:
            return
        self._auth.is_locked = True
        dlg = LockScreenDialog(self.auth_service, self._auth, self)
        dlg.exec()

    def sign_out(self) -> None:
        if self._auth is None:
            return
        if self.monitor.current_session is not None:
            sess = self.monitor.current_session
            confirm = ConfirmModalDialog(
                title="Active Shift — Check Out & Sign Out",
                message="You are currently checked in. End your shift and sign out?",
                confirm_text="Yes, Sign Out",
                cancel_text="Cancel",
                danger=True,
                stats_rows=[
                    ("Checked In At", sess.checkin_at.strftime("%I:%M:%S %p")),
                    ("Active Work", format_duration(sess.active_seconds)),
                    ("Idle Time", format_duration(sess.idle_seconds)),
                    ("Break Time", format_duration(self.monitor.live_break_seconds())),
                ],
                parent=self,
            )
            if confirm.exec() != QDialog.DialogCode.Accepted:
                return
            self.monitor.check_out("Signed out")
            self.sync_service.enqueue_telemetry_snapshot(
                self.monitor.current_window, self.monitor.is_idle, flush_now=True
            )

        self._refresh_timer.stop()
        self.monitor.detach_user()
        self.sync_service.detach_user()
        self.auth_service.signout_persistent()
        self._auth = None
        self.auth_view.refresh_accounts()
        self.root_stack.setCurrentIndex(0)

    def quit_application(self) -> None:
        if self.monitor.current_session is not None:
            self.monitor.check_out("Application closed")
            self.sync_service.enqueue_telemetry_snapshot(
                self.monitor.current_window, self.monitor.is_idle, flush_now=False
            )
        self._refresh_timer.stop()
        self.monitor.detach_user()
        self._force_quit = True
        if self._tray:
            self._tray.hide()
        self.db.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        if (
            not self._force_quit
            and self._auth is not None
            and self._tray is not None
            and self._auth.user.settings.get("minimize_to_tray", True)
        ):
            event.ignore()
            self.hide()
            self._tray.showMessage(
                APP_NAME,
                "Pulse Tracker continues running securely in the system tray.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return

        if self.monitor.current_session is not None:
            self.monitor.check_out("Window closed")
        self._refresh_timer.stop()
        self.monitor.detach_user()
        self.db.close()
        super().closeEvent(event)
