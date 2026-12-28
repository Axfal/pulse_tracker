"""Local Sign In and Sign Up authentication view with WhatsApp-teal aesthetic."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import PALETTE
from pulse_tracker.core.auth import AuthError, AuthService, AuthSession
from pulse_tracker.core.security import validate_password_strength
from pulse_tracker.ui.brand import get_logo_pixmap, get_vector_icon


class AuthView(QWidget):
    """Centered two-column local authentication view (Sign In & Local Sign Up)."""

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
        card.setFixedWidth(860)
        card.setMinimumHeight(540)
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
            "Private, local-first desktop activity & productivity intelligence."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #E7F8F2; font-size: 13.5px; line-height: 1.4;")
        bp.addWidget(subtitle)

        bp.addSpacing(12)
        features = [
            ("shield", "100% Local & Encrypted Storage"),
            ("play", "Check-In, Break & Shift Tracking"),
            ("apps", "Ranked App & Browser Time Analytics"),
            ("camera", "Random Encrypted Screenshots"),
            ("table", "Daily, Weekly, Monthly & Yearly Tables"),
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
        foot = QLabel("Cross-platform • Zero cloud telemetry")
        foot.setStyleSheet("color: #D9FDD3; font-size: 11px; font-weight: 600;")
        bp.addWidget(foot)
        card_layout.addWidget(brand_panel)

        # Right Form Panel
        form_panel = QWidget()
        fp = QVBoxLayout(form_panel)
        fp.setContentsMargins(38, 34, 38, 34)
        fp.setSpacing(14)

        # Mode switcher
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.btn_tab_signin = QPushButton("Sign In")
        self.btn_tab_signin.setObjectName("SegmentBtn")
        self.btn_tab_signin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_signin.clicked.connect(lambda: self._switch_mode(0))

        self.btn_tab_signup = QPushButton("Create Local Account")
        self.btn_tab_signup.setObjectName("SegmentBtn")
        self.btn_tab_signup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_signup.clicked.connect(lambda: self._switch_mode(1))

        mode_row.addWidget(self.btn_tab_signin)
        mode_row.addWidget(self.btn_tab_signup)
        mode_row.addStretch(1)
        fp.addLayout(mode_row)

        self.error_banner = QLabel()
        self.error_banner.setWordWrap(True)
        self.error_banner.setVisible(False)
        self.error_banner.setStyleSheet(
            f"background-color: {PALETTE['status_danger_bg']}; color: {PALETTE['status_danger']}; "
            "border: 1px solid #FCA5A5; border-radius: 8px; padding: 8px 12px; font-weight: 600;"
        )
        fp.addWidget(self.error_banner)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_signin_page())
        self.stack.addWidget(self._build_signup_page())
        fp.addWidget(self.stack, 1)

        card_layout.addWidget(form_panel, 1)
        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        self._switch_mode(0)

    def _build_signin_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(12)

        h = QLabel("Welcome back")
        h.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(h)

        sub = QLabel("Sign in locally with your name or username and password.")
        sub.setObjectName("MutedLabel")
        lay.addWidget(sub)
        lay.addSpacing(4)

        lbl_user = QLabel("Name or Username")
        lbl_user.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        lay.addWidget(lbl_user)

        self.signin_identifier = QComboBox()
        self.signin_identifier.setEditable(True)
        self.signin_identifier.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.signin_identifier.lineEdit().setPlaceholderText("e.g. alex_dev or Alex Rivera")
        self.signin_identifier.setMinimumHeight(40)
        lay.addWidget(self.signin_identifier)

        lbl_pw = QLabel("Password")
        lbl_pw.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        lay.addWidget(lbl_pw)

        pw_row = QHBoxLayout()
        pw_row.setSpacing(6)
        self.signin_password = QLineEdit()
        self.signin_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.signin_password.setPlaceholderText("Enter your local password")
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
        lay.addLayout(pw_row)

        lay.addSpacing(8)
        self.btn_signin = QPushButton("Sign In to Dashboard")
        self.btn_signin.setObjectName("PrimaryBtn")
        self.btn_signin.setMinimumHeight(44)
        self.btn_signin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_signin.clicked.connect(self._handle_signin)
        lay.addWidget(self.btn_signin)

        lay.addStretch(1)

        hint = QLabel("New on this computer? Switch to 'Create Local Account' above.")
        hint.setObjectName("MutedLabel")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(hint)
        return w

    def _build_signup_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(9)

        h = QLabel("Create your local profile")
        h.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(h)

        row_names = QHBoxLayout()
        row_names.setSpacing(10)

        col1 = QVBoxLayout()
        col1.setSpacing(4)
        col1.addWidget(QLabel("Full Name"))
        self.signup_name = QLineEdit()
        self.signup_name.setPlaceholderText("Alex Rivera")
        self.signup_name.setMinimumHeight(38)
        col1.addWidget(self.signup_name)
        row_names.addLayout(col1)

        col2 = QVBoxLayout()
        col2.setSpacing(4)
        col2.addWidget(QLabel("Username"))
        self.signup_username = QLineEdit()
        self.signup_username.setPlaceholderText("alex_dev")
        self.signup_username.setMinimumHeight(38)
        col2.addWidget(self.signup_username)
        row_names.addLayout(col2)
        lay.addLayout(row_names)

        lay.addWidget(QLabel("Role / Team (Optional)"))
        self.signup_role = QLineEdit()
        self.signup_role.setPlaceholderText("e.g. Software Engineer, Designer, Analyst")
        self.signup_role.setMinimumHeight(38)
        lay.addWidget(self.signup_role)

        lay.addWidget(QLabel("Password"))
        self.signup_password = QLineEdit()
        self.signup_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.signup_password.setPlaceholderText("Minimum 6 characters")
        self.signup_password.setMinimumHeight(38)
        self.signup_password.textChanged.connect(self._update_strength_meter)
        lay.addWidget(self.signup_password)

        self.strength_bar = QProgressBar()
        self.strength_bar.setRange(0, 4)
        self.strength_bar.setValue(0)
        self.strength_bar.setTextVisible(False)
        self.strength_bar.setFixedHeight(5)
        lay.addWidget(self.strength_bar)

        self.strength_lbl = QLabel("Use at least 6 characters (8+ with uppercase & numbers recommended)")
        self.strength_lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11px;")
        lay.addWidget(self.strength_lbl)

        lay.addWidget(QLabel("Confirm Password"))
        self.signup_confirm = QLineEdit()
        self.signup_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.signup_confirm.setPlaceholderText("Re-enter password")
        self.signup_confirm.setMinimumHeight(38)
        self.signup_confirm.returnPressed.connect(self._handle_signup)
        lay.addWidget(self.signup_confirm)

        lay.addSpacing(4)
        self.btn_signup = QPushButton("Create Account && Open Dashboard")
        self.btn_signup.setObjectName("PrimaryBtn")
        self.btn_signup.setMinimumHeight(42)
        self.btn_signup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_signup.clicked.connect(self._handle_signup)
        lay.addWidget(self.btn_signup)
        lay.addStretch(1)
        return w

    @staticmethod
    def _toggle_password_echo(edit: QLineEdit, btn: QPushButton, visible: bool) -> None:
        edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        btn.setText("Hide" if visible else "Show")

    def _switch_mode(self, idx: int) -> None:
        self.error_banner.setVisible(False)
        self.stack.setCurrentIndex(idx)
        for i, btn in ((0, self.btn_tab_signin), (1, self.btn_tab_signup)):
            btn.setProperty("active", i == idx)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def refresh_accounts(self) -> None:
        """Populate saved local usernames and switch to Sign Up automatically if none exist."""
        usernames = self.auth_service.db.list_usernames()
        self.signin_identifier.clear()
        self.signin_identifier.addItems(usernames)
        if not usernames:
            self._switch_mode(1)
        else:
            self.signin_identifier.setCurrentIndex(0)
            self._switch_mode(0)
        self.signin_password.clear()

    def _update_strength_meter(self, text: str) -> None:
        if not text:
            self.strength_bar.setValue(0)
            self.strength_lbl.setText("Use at least 6 characters")
            return
        _ok, msg, score = validate_password_strength(text)
        self.strength_bar.setValue(score)
        color = (
            PALETTE["status_danger"]
            if score <= 1
            else PALETTE["status_break"]
            if score == 2
            else PALETTE["teal_primary"]
        )
        self.strength_bar.setStyleSheet(
            f"QProgressBar::chunk {{ background-color: {color}; border-radius: 3px; }}"
        )
        self.strength_lbl.setText(msg)

    def _show_error(self, message: str) -> None:
        self.error_banner.setText(message)
        self.error_banner.setVisible(True)

    def _handle_signin(self) -> None:
        self.error_banner.setVisible(False)
        ident = self.signin_identifier.currentText()
        pw = self.signin_password.text()
        try:
            session: AuthSession = self.auth_service.signin(ident, pw)
        except AuthError as exc:
            self._show_error(str(exc))
            return
        self.signin_password.clear()
        self.authenticated.emit(session)

    def _handle_signup(self) -> None:
        self.error_banner.setVisible(False)
        try:
            session: AuthSession = self.auth_service.signup(
                full_name=self.signup_name.text(),
                username=self.signup_username.text(),
                password=self.signup_password.text(),
                confirm_password=self.signup_confirm.text(),
                role=self.signup_role.text() or "Member",
            )
        except AuthError as exc:
            self._show_error(str(exc))
            return
        self.signup_password.clear()
        self.signup_confirm.clear()
        self.authenticated.emit(session)
