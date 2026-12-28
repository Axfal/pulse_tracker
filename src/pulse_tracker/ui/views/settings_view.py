"""User profile, security/password rotation, tracking preferences, and local vault settings."""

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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import DEFAULT_SETTINGS, PALETTE, get_data_dir
from pulse_tracker.core.auth import AuthError, AuthService, AuthSession
from pulse_tracker.core.database import DatabaseManager


class SettingsView(QWidget):
    """Profile, password security, screenshot interval, and idle/auto-lock configuration."""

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
        self.full_name_edit.setText(u.full_name)
        self.role_edit.setText(u.role)
        self.username_lbl.setText(f"@{u.username}")

        self.spin_poll.setValue(int(s["poll_interval_seconds"]))
        self.spin_idle.setValue(int(s["idle_threshold_seconds"]))
        self.spin_autolock.setValue(int(s["auto_lock_minutes"]))
        self.chk_shots_enabled.setChecked(bool(s["screenshots_enabled"]))
        self.spin_shot_min.setValue(int(s["screenshot_min_minutes"]))
        self.spin_shot_max.setValue(int(s["screenshot_max_minutes"]))
        self.chk_encrypt_shots.setChecked(bool(s["encrypt_screenshots"]))
        self.chk_tray.setChecked(bool(s["minimize_to_tray"]))
        self.excluded_edit.setText(", ".join(s.get("excluded_apps", [])))
        self._refresh_permission_badge(str(s.get("screenshot_permission_status", "not_asked")))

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

        title = QLabel("Settings & Local Security")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        # Card 1: Profile
        prof_card = QFrame()
        prof_card.setObjectName("Card")
        pl = QVBoxLayout(prof_card)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(10)
        p_head = QLabel("Local Profile")
        p_head.setObjectName("SectionTitle")
        pl.addWidget(p_head)

        row_u = QHBoxLayout()
        row_u.addWidget(QLabel("Username:"))
        self.username_lbl = QLabel("@user")
        self.username_lbl.setObjectName("MintPill")
        row_u.addWidget(self.username_lbl)
        row_u.addStretch(1)
        pl.addLayout(row_u)

        row_fields = QHBoxLayout()
        row_fields.setSpacing(12)
        c1 = QVBoxLayout()
        c1.addWidget(QLabel("Full Name"))
        self.full_name_edit = QLineEdit()
        c1.addWidget(self.full_name_edit)
        row_fields.addLayout(c1)

        c2 = QVBoxLayout()
        c2.addWidget(QLabel("Role / Department"))
        self.role_edit = QLineEdit()
        c2.addWidget(self.role_edit)
        row_fields.addLayout(c2)
        pl.addLayout(row_fields)

        btn_prof = QPushButton("Save Profile")
        btn_prof.setObjectName("PrimaryBtn")
        btn_prof.setFixedWidth(160)
        btn_prof.clicked.connect(self._save_profile)
        pl.addWidget(btn_prof)
        root.addWidget(prof_card)

        # Card 2: Tracking & Screenshots
        trk_card = QFrame()
        trk_card.setObjectName("Card")
        tl = QVBoxLayout(trk_card)
        tl.setContentsMargins(20, 18, 20, 18)
        tl.setSpacing(12)
        t_head = QLabel("Activity Tracking & Random Screenshots")
        t_head.setObjectName("SectionTitle")
        tl.addWidget(t_head)

        grid_row1 = QHBoxLayout()
        grid_row1.setSpacing(16)
        grid_row1.addWidget(QLabel("Poll Interval (sec):"))
        self.spin_poll = QSpinBox()
        self.spin_poll.setRange(1, 30)
        grid_row1.addWidget(self.spin_poll)

        grid_row1.addWidget(QLabel("Idle Threshold (sec):"))
        self.spin_idle = QSpinBox()
        self.spin_idle.setRange(15, 3600)
        grid_row1.addWidget(self.spin_idle)

        grid_row1.addWidget(QLabel("Auto-Lock Idle (min, 0=off):"))
        self.spin_autolock = QSpinBox()
        self.spin_autolock.setRange(0, 120)
        grid_row1.addWidget(self.spin_autolock)
        grid_row1.addStretch(1)
        tl.addLayout(grid_row1)

        self.chk_shots_enabled = QCheckBox("Enable Random Screenshots while Checked In & Active")
        tl.addWidget(self.chk_shots_enabled)

        shot_row = QHBoxLayout()
        shot_row.setSpacing(12)
        shot_row.addWidget(QLabel("Random Interval Min (min):"))
        self.spin_shot_min = QSpinBox()
        self.spin_shot_min.setRange(1, 60)
        shot_row.addWidget(self.spin_shot_min)

        shot_row.addWidget(QLabel("Max (min):"))
        self.spin_shot_max = QSpinBox()
        self.spin_shot_max.setRange(1, 120)
        shot_row.addWidget(self.spin_shot_max)
        shot_row.addStretch(1)
        tl.addLayout(shot_row)

        self.chk_encrypt_shots = QCheckBox("Encrypt screenshots at rest using AES-GCM / Fernet vault key")
        tl.addWidget(self.chk_encrypt_shots)

        perm_row = QHBoxLayout()
        perm_row.setSpacing(10)
        perm_row.addWidget(QLabel("Screenshot Permission:"))
        self.perm_status_lbl = QLabel("Not Asked")
        self.perm_status_lbl.setObjectName("MintPill")
        perm_row.addWidget(self.perm_status_lbl)

        self.btn_grant_perm = QPushButton("Grant Permission")
        self.btn_grant_perm.clicked.connect(lambda: self._set_screenshot_permission("granted"))
        self.btn_restrict_perm = QPushButton("Restrict Permission")
        self.btn_restrict_perm.setObjectName("DangerBtn")
        self.btn_restrict_perm.clicked.connect(lambda: self._set_screenshot_permission("denied"))
        perm_row.addWidget(self.btn_grant_perm)
        perm_row.addWidget(self.btn_restrict_perm)
        perm_row.addStretch(1)
        tl.addLayout(perm_row)

        self.chk_tray = QCheckBox("Minimize to System Tray when closing main window")
        tl.addWidget(self.chk_tray)

        tl.addWidget(QLabel("Excluded Apps (comma-separated, masked as Private App):"))
        self.excluded_edit = QLineEdit()
        self.excluded_edit.setPlaceholderText("e.g. KeePassXC, 1Password, Signal")
        tl.addWidget(self.excluded_edit)

        btn_save_trk = QPushButton("Save Tracking Preferences")
        btn_save_trk.setObjectName("PrimaryBtn")
        btn_save_trk.setFixedWidth(220)
        btn_save_trk.clicked.connect(self._save_tracking)
        tl.addWidget(btn_save_trk)
        root.addWidget(trk_card)

        # Card 3: Change Password
        sec_card = QFrame()
        sec_card.setObjectName("Card")
        sl = QVBoxLayout(sec_card)
        sl.setContentsMargins(20, 18, 20, 18)
        sl.setSpacing(10)
        s_head = QLabel("Security — Change Local Password")
        s_head.setObjectName("SectionTitle")
        sl.addWidget(s_head)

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
        btn_pw.setFixedWidth(180)
        btn_pw.clicked.connect(self._change_password)
        sl.addWidget(btn_pw)

        vault_path = QLabel(f"Local Encrypted Data Directory: {get_data_dir()}")
        vault_path.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11.5px;")
        sl.addWidget(vault_path)
        root.addWidget(sec_card)
        root.addStretch(1)

    def _save_profile(self) -> None:
        if self._auth is None:
            return
        name = self.full_name_edit.text().strip()
        if len(name) < 2:
            QMessageBox.warning(self, "Invalid Name", "Full name must be at least 2 characters.")
            return
        updated = self.db.update_user_profile(self._auth.user.id, name, self.role_edit.text())
        self._auth.user = updated
        self.profile_updated.emit(updated.full_name)
        QMessageBox.information(self, "Saved", "Profile updated successfully.")

    def _save_tracking(self) -> None:
        if self._auth is None:
            return
        s_min = self.spin_shot_min.value()
        s_max = max(s_min, self.spin_shot_max.value())
        self.spin_shot_max.setValue(s_max)
        excluded = [x.strip() for x in self.excluded_edit.text().split(",") if x.strip()]

        new_settings = {
            **self._auth.user.settings,
            "poll_interval_seconds": self.spin_poll.value(),
            "idle_threshold_seconds": self.spin_idle.value(),
            "auto_lock_minutes": self.spin_autolock.value(),
            "screenshots_enabled": self.chk_shots_enabled.isChecked(),
            "screenshot_min_minutes": s_min,
            "screenshot_max_minutes": s_max,
            "encrypt_screenshots": self.chk_encrypt_shots.isChecked(),
            "minimize_to_tray": self.chk_tray.isChecked(),
            "excluded_apps": excluded,
        }
        updated = self.db.update_user_settings(self._auth.user.id, new_settings)
        self._auth.user = updated
        self.settings_saved.emit()
        QMessageBox.information(self, "Preferences Saved", "Tracking and screenshot settings applied.")

    def _refresh_permission_badge(self, status: str) -> None:
        if status == "granted":
            self.perm_status_lbl.setText("Granted")
            self.perm_status_lbl.setStyleSheet(
                f"background-color: {PALETTE['mint_soft']}; color: {PALETTE['teal_dark']}; "
                "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 12px;"
            )
        else:
            self.perm_status_lbl.setText("Restricted / Not Granted (Will ask on next open)")
            self.perm_status_lbl.setStyleSheet(
                f"background-color: {PALETTE['status_danger_bg']}; color: {PALETTE['status_danger']}; "
                "border-radius: 10px; padding: 4px 10px; font-weight: 700; font-size: 12px;"
            )

    def _set_screenshot_permission(self, status: str) -> None:
        if self._auth is None:
            return
        granted = status == "granted"
        self.chk_shots_enabled.setChecked(granted)
        new_settings = {
            **self._auth.user.settings,
            "screenshot_permission_status": status,
            "screenshots_enabled": granted,
        }
        updated = self.db.update_user_settings(self._auth.user.id, new_settings)
        self._auth.user = updated
        self._refresh_permission_badge(status)
        self.settings_saved.emit()
        if granted:
            QMessageBox.information(
                self, "Permission Granted", "Screenshot permission granted. You won't be prompted again."
            )
        else:
            QMessageBox.information(
                self,
                "Permission Restricted",
                "Screenshot permission is now restricted. Pulse Tracker will ask again on next launch.",
            )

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
        QMessageBox.information(self, "Password Updated", "Your local password and vault key were rotated.")
