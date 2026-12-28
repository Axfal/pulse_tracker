"""User profile, password rotation (synced to Admin), and read-only Admin Policy status."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import DEFAULT_SETTINGS, PALETTE, get_data_dir
from pulse_tracker.core.auth import AuthError, AuthService, AuthSession
from pulse_tracker.core.database import DatabaseManager


class SettingsView(QWidget):
    """Profile display, password sync, and Admin-controlled policy overview."""

    settings_saved = Signal()
    profile_updated = Signal(str)

    def __init__(
        self,
        db: DatabaseManager,
        auth_service: AuthService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.auth_service = auth_service
        self._auth: AuthSession | None = None
        self._build_ui()

    def set_auth_session(self, session: AuthSession | None) -> None:
        self._auth = session
        if session is None:
            return
        u = session.user
        s = {**DEFAULT_SETTINGS, **u.settings}
        self.full_name_val.setText(u.full_name)
        self.username_lbl.setText(f"@{u.username}")
        self.role_val.setText(u.role)
        self.chk_tray.setChecked(bool(s.get("minimize_to_tray", True)))

        shots_state = (
            f"Enabled ({s.get('screenshot_min_minutes', 1)}–{s.get('screenshot_max_minutes', 10)}m random)"
            if s.get("screenshots_enabled", True)
            else "Disabled by Admin"
        )
        self.policy_summary_lbl.setText(
            f"Idle Threshold: {s.get('idle_threshold_seconds', 120)}s  •  "
            f"Poll Interval: {s.get('poll_interval_seconds', 2)}s  •  "
            f"Random Screenshots: {shots_state}  •  "
            f"Auto-Lock: {s.get('auto_lock_minutes', 15)}m"
        )

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        host = QWidget()
        scroll.setWidget(host)
        root = QVBoxLayout(host)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        title = QLabel("Settings & Security")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        # Card 1: Admin-Managed Account Profile
        prof_card = QFrame()
        prof_card.setObjectName("Card")
        pl = QVBoxLayout(prof_card)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(10)
        p_head = QLabel("Account Profile (Managed by Admin)")
        p_head.setObjectName("SectionTitle")
        pl.addWidget(p_head)

        row_u = QHBoxLayout()
        row_u.setSpacing(12)
        self.full_name_val = QLabel("User")
        self.full_name_val.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.username_lbl = QLabel("@user")
        self.username_lbl.setObjectName("MintPill")
        self.role_val = QLabel("Member")
        self.role_val.setObjectName("MutedLabel")
        row_u.addWidget(self.full_name_val)
        row_u.addWidget(self.username_lbl)
        row_u.addWidget(self.role_val)
        row_u.addStretch(1)
        pl.addLayout(row_u)

        self.chk_tray = QCheckBox("Minimize to System Tray when closing main window")
        self.chk_tray.toggled.connect(self._save_tray_pref)
        pl.addWidget(self.chk_tray)
        root.addWidget(prof_card)

        # Card 2: Read-Only Admin Tracking Policy
        pol_card = QFrame()
        pol_card.setObjectName("Card")
        pol_lay = QVBoxLayout(pol_card)
        pol_lay.setContentsMargins(20, 18, 20, 18)
        pol_lay.setSpacing(8)
        pol_head = QLabel("Active Tracking & Screenshot Policy (Admin Controlled)")
        pol_head.setObjectName("SectionTitle")
        pol_lay.addWidget(pol_head)

        self.policy_summary_lbl = QLabel("Synced automatically from your Admin Control Panel.")
        self.policy_summary_lbl.setWordWrap(True)
        self.policy_summary_lbl.setStyleSheet(
            f"background-color: {PALETTE['mint_soft']}; color: {PALETTE['teal_dark']}; "
            "border-radius: 10px; padding: 10px 14px; font-weight: 600; font-size: 12.5px;"
        )
        pol_lay.addWidget(self.policy_summary_lbl)

        note = QLabel(
            "Activity tracking intervals and random screenshot rules are configured centrally by your Administrator."
        )
        note.setObjectName("MutedLabel")
        pol_lay.addWidget(note)
        root.addWidget(pol_card)

        # Card 3: Change Password (Syncs to Admin Vault)
        sec_card = QFrame()
        sec_card.setObjectName("Card")
        sl = QVBoxLayout(sec_card)
        sl.setContentsMargins(20, 18, 20, 18)
        sl.setSpacing(10)
        s_head = QLabel("Security — Change Password")
        s_head.setObjectName("SectionTitle")
        sl.addWidget(s_head)

        pw_note = QLabel(
            "Changing your password updates your synced account immediately (requires internet connection)."
        )
        pw_note.setObjectName("MutedLabel")
        sl.addWidget(pw_note)

        pw_row = QHBoxLayout()
        pw_row.setSpacing(10)
        self.cur_pw = QLineEdit()
        self.cur_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.cur_pw.setPlaceholderText("Current password")
        self.new_pw = QLineEdit()
        self.new_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.new_pw.setPlaceholderText("New password")
        self.conf_pw = QLineEdit()
        self.conf_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.conf_pw.setPlaceholderText("Confirm new password")
        pw_row.addWidget(self.cur_pw)
        pw_row.addWidget(self.new_pw)
        pw_row.addWidget(self.conf_pw)
        sl.addLayout(pw_row)

        btn_pw = QPushButton("Update Password")
        btn_pw.setObjectName("PrimaryBtn")
        btn_pw.setFixedWidth(180)
        btn_pw.clicked.connect(self._change_password)
        sl.addWidget(btn_pw)

        vault_path = QLabel(f"Local Cache & Offline Queue Directory: {get_data_dir()}")
        vault_path.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11.5px;")
        sl.addWidget(vault_path)
        root.addWidget(sec_card)
        root.addStretch(1)

    def _save_tray_pref(self, checked: bool) -> None:
        if self._auth is None:
            return
        updated = self.db.update_user_settings(
            self._auth.user.id,
            {**self._auth.user.settings, "minimize_to_tray": checked},
        )
        self._auth.user = updated
        self.settings_saved.emit()

    def _change_password(self) -> None:
        if self._auth is None:
            return
        try:
            self.auth_service.change_password(
                self._auth,
                self.cur_pw.text(),
                self.new_pw.text(),
                self.conf_pw.text(),
            )
        except AuthError as exc:
            QMessageBox.warning(self, "Password Update Failed", str(exc))
            return
        self.cur_pw.clear()
        self.new_pw.clear()
        self.conf_pw.clear()
        QMessageBox.information(
            self,
            "Password Updated",
            "Your password has been updated and synced with your Admin workspace.",
        )
