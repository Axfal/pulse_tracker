"""Online Sign-In authentication view (users are created & managed by Admin)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import DEFAULT_BACKEND_URL, PALETTE
from pulse_tracker.core.auth import AuthError, AuthService, AuthSession
from pulse_tracker.ui.brand import get_logo_pixmap, get_vector_icon


class AuthView(QWidget):
    """Centered two-column online authentication view (Sign In only; Admin creates users)."""

    authenticated = Signal(object)  # AuthSession

    def __init__(self, auth_service: AuthService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.auth_service = auth_service
        self._build_ui()
        self.refresh_accounts()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)

        card = QFrame()
        card.setObjectName("AuthCard")
        card.setFixedWidth(840)
        card.setMinimumHeight(500)
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # Left Brand Panel
        brand_panel = QFrame()
        brand_panel.setObjectName("AuthBrandPanel")
        brand_panel.setFixedWidth(340)
        bp = QVBoxLayout(brand_panel)
        bp.setContentsMargins(32, 36, 32, 36)
        bp.setSpacing(14)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(get_logo_pixmap(76))
        bp.addWidget(logo_lbl)

        title = QLabel("Pulse Tracker")
        title.setStyleSheet("color: #FFFFFF; font-size: 26px; font-weight: 800;")
        bp.addWidget(title)

        subtitle = QLabel(
            "Enterprise desktop activity & productivity tracker synced with your team Admin."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #E7F8F2; font-size: 13.5px; line-height: 1.4;")
        bp.addWidget(subtitle)

        bp.addSpacing(10)
        features = [
            ("shield", "Admin-Managed Accounts & Security"),
            ("play", "Check-In, Break & Daily Work Ticket"),
            ("apps", "Ranked App & Browser Web-App Time"),
            ("camera", "Admin-Controlled Random Screenshots"),
            ("table", "Offline Queue + Real-Time Cloud Sync"),
        ]
        for icon_name, text in features:
            f_row = QHBoxLayout()
            f_row.setSpacing(10)
            ic = QLabel()
            ic.setPixmap(get_vector_icon(icon_name, "#D9FDD3", 17).pixmap(17, 17))
            f_row.addWidget(ic)
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #FFFFFF; font-size: 12.5px; font-weight: 600;")
            f_row.addWidget(lbl, 1)
            bp.addLayout(f_row)

        bp.addStretch(1)
        foot = QLabel("Persistent session • Stays signed in until Sign Out")
        foot.setStyleSheet("color: #D9FDD3; font-size: 11px; font-weight: 600;")
        bp.addWidget(foot)
        card_layout.addWidget(brand_panel)

        # Right Sign-In Panel (No Sign Up — Admin creates all users)
        form_panel = QWidget()
        fp = QVBoxLayout(form_panel)
        fp.setContentsMargins(38, 36, 38, 36)
        fp.setSpacing(12)

        h = QLabel("Sign In to Workspace")
        h.setStyleSheet("font-size: 22px; font-weight: 800;")
        fp.addWidget(h)

        sub = QLabel(
            "Sign in with the username and password provided by your Administrator. "
            "Internet connection is required for sign-in."
        )
        sub.setWordWrap(True)
        sub.setObjectName("MutedLabel")
        fp.addWidget(sub)

        self.error_banner = QLabel()
        self.error_banner.setWordWrap(True)
        self.error_banner.setVisible(False)
        self.error_banner.setStyleSheet(
            f"background-color: {PALETTE['status_danger_bg']}; color: {PALETTE['status_danger']}; "
            "border: 1px solid #FCA5A5; border-radius: 8px; padding: 8px 12px; font-weight: 600;"
        )
        fp.addWidget(self.error_banner)

        lbl_user = QLabel("Username or Full Name")
        lbl_user.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        fp.addWidget(lbl_user)

        self.signin_identifier = QComboBox()
        self.signin_identifier.setEditable(True)
        self.signin_identifier.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.signin_identifier.lineEdit().setPlaceholderText("e.g. sara_k")
        self.signin_identifier.setMinimumHeight(40)
        fp.addWidget(self.signin_identifier)

        lbl_pw = QLabel("Password")
        lbl_pw.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        fp.addWidget(lbl_pw)

        pw_row = QHBoxLayout()
        pw_row.setSpacing(6)
        self.signin_password = QLineEdit()
        self.signin_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.signin_password.setPlaceholderText("Enter password from Admin")
        self.signin_password.setMinimumHeight(40)
        self.signin_password.returnPressed.connect(self._handle_signin)
        pw_row.addWidget(self.signin_password, 1)

        self.btn_signin_eye = QPushButton("Show")
        self.btn_signin_eye.setCheckable(True)
        self.btn_signin_eye.setMinimumHeight(40)
        self.btn_signin_eye.toggled.connect(
            lambda checked: self._toggle_password_echo(self.signin_password, self.btn_signin_eye, checked)
        )
        pw_row.addWidget(self.btn_signin_eye)
        fp.addLayout(pw_row)

        lbl_srv = QLabel("Admin Server URL")
        lbl_srv.setStyleSheet("font-weight: 600; font-size: 12px; color: #54656F;")
        fp.addWidget(lbl_srv)

        self.server_url_edit = QLineEdit(DEFAULT_BACKEND_URL)
        self.server_url_edit.setPlaceholderText("https://your-vercel-app.vercel.app")
        self.server_url_edit.setMinimumHeight(36)
        fp.addWidget(self.server_url_edit)

        fp.addSpacing(8)
        self.btn_signin = QPushButton("Sign In Online")
        self.btn_signin.setObjectName("PrimaryBtn")
        self.btn_signin.setMinimumHeight(44)
        self.btn_signin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_signin.clicked.connect(self._handle_signin)
        fp.addWidget(self.btn_signin)

        fp.addStretch(1)
        hint = QLabel("Forgot your password? Contact your Administrator to view or reset it.")
        hint.setObjectName("MutedLabel")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        fp.addWidget(hint)

        card_layout.addWidget(form_panel, 1)
        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

    @staticmethod
    def _toggle_password_echo(edit: QLineEdit, btn: QPushButton, visible: bool) -> None:
        edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        btn.setText("Hide" if visible else "Show")

    def refresh_accounts(self) -> None:
        usernames = self.auth_service.db.list_usernames()
        self.signin_identifier.clear()
        self.signin_identifier.addItems(usernames)
        if usernames:
            self.signin_identifier.setCurrentIndex(0)
        self.signin_password.clear()
        self.error_banner.setVisible(False)

    def _show_error(self, message: str) -> None:
        self.error_banner.setText(message)
        self.error_banner.setVisible(True)

    def _handle_signin(self) -> None:
        self.error_banner.setVisible(False)
        ident = self.signin_identifier.currentText()
        pw = self.signin_password.text()
        srv = self.server_url_edit.text().strip() or DEFAULT_BACKEND_URL
        self.btn_signin.setEnabled(False)
        self.btn_signin.setText("Authenticating...")
        try:
            session: AuthSession = self.auth_service.signin_online(ident, pw, server_url=srv)
        except AuthError as exc:
            self._show_error(str(exc))
            return
        finally:
            self.btn_signin.setEnabled(True)
            self.btn_signin.setText("Sign In Online")

        self.signin_password.clear()
        self.authenticated.emit(session)
