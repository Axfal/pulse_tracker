"""Centered in-window modal overlays and dialogs for alerts, screenshot consent, and Daily Work Tickets."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QEvent, QEventLoop, QMarginsF, QObject, Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import PALETTE
from pulse_tracker.core.analytics import format_duration, format_ticket_text
from pulse_tracker.core.models import DailyWorkTicket
from pulse_tracker.tracking.screenshot import (
    check_os_screenshot_permission,
    request_os_screenshot_permission,
)
from pulse_tracker.ui.brand import get_logo_pixmap, get_vector_icon


def _center_on_parent_or_screen(dialog: QDialog) -> None:
    """Fallback centering for standalone dialogs."""
    dialog.adjustSize()
    parent = dialog.parentWidget()
    if parent is not None and parent.isVisible():
        target_center = parent.frameGeometry().center()
    else:
        screen = QGuiApplication.primaryScreen()
        target_center = screen.availableGeometry().center() if screen else dialog.rect().center()
    geo = dialog.frameGeometry()
    geo.moveCenter(target_center)
    dialog.move(geo.topLeft())


class CenteredModalOverlay(QWidget):
    """In-window dimmed scrim that guarantees dead-center modal placement on Wayland, X11, Windows, and macOS."""

    def __init__(self, card: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self._card = card
        self._loop: QEventLoop | None = None
        self._accepted = False

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setGeometry(parent.rect())
        parent.installEventFilter(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape:
                self.finish(False)
                return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(17, 27, 33, 125))
        painter.end()

    def run_modal(self) -> bool:
        self.show()
        self.raise_()
        self._card.setFocus()
        loop = QEventLoop(self)
        self._loop = loop
        loop.exec()
        if self.parentWidget() is not None:
            self.parentWidget().removeEventFilter(self)
        self.hide()
        self.deleteLater()
        return self._accepted

    def finish(self, accepted: bool) -> None:
        self._accepted = accepted
        if self._loop is not None and self._loop.isRunning():
            self._loop.quit()


class ConfirmModalDialog(QDialog):
    """Centered confirmation alert dialog styled in White & WhatsApp Teal with optional shift summary."""

    def __init__(
        self,
        title: str,
        message: str,
        confirm_text: str = "Yes, Check Out",
        cancel_text: str = "Cancel",
        danger: bool = True,
        stats_rows: list[tuple[str, str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._overlay: CenteredModalOverlay | None = None

        self.card = QFrame()
        self.card.setObjectName("AuthCard")
        self.card.setFixedWidth(470)

        outer = QVBoxLayout(self.card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Clean full-bleed header banner (matches DailyWorkTicketDialog without drop-shadow artifacts)
        hdr = QFrame()
        hdr.setObjectName("ConfirmHeader")
        if danger:
            hdr.setStyleSheet(
                "#ConfirmHeader { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                "stop:0 #991B1B, stop:1 #DC2626); "
                "border-top-left-radius: 17px; border-top-right-radius: 17px; }"
            )
        else:
            hdr.setStyleSheet(
                f"#ConfirmHeader {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                f"stop:0 {PALETTE['teal_dark']}, stop:1 {PALETTE['teal_primary']}); "
                f"border-top-left-radius: 17px; border-top-right-radius: 17px; }}"
            )
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(22, 16, 22, 16)
        hl.setSpacing(12)

        icon_badge = QLabel()
        icon_badge.setFixedSize(40, 40)
        icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_badge.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.18); "
            "border: 1px solid rgba(255, 255, 255, 0.32); "
            "border-radius: 20px;"
        )
        icon_badge.setPixmap(
            get_vector_icon("stop" if danger else "shield", "#FFFFFF", 18).pixmap(18, 18)
        )
        hl.addWidget(icon_badge)

        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        h = QLabel(title)
        h.setStyleSheet("color: #FFFFFF; font-size: 16px; font-weight: 800; background: transparent;")
        h_sub = QLabel("Shift Attendance Confirmation" if danger else "Pulse Tracker Confirmation")
        h_sub.setStyleSheet("color: rgba(255, 255, 255, 0.85); font-size: 11.5px; font-weight: 600; background: transparent;")
        h_col.addWidget(h)
        h_col.addWidget(h_sub)
        hl.addLayout(h_col, 1)
        outer.addWidget(hdr)

        lay = QVBoxLayout()
        lay.setContentsMargins(24, 18, 24, 22)
        lay.setSpacing(14)

        body = QLabel(message)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignLeft)
        body.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 13px; line-height: 1.45;")
        lay.addWidget(body)

        if stats_rows:
            stats_frame = QFrame()
            stats_frame.setObjectName("ConfirmStatsBox")
            stats_frame.setStyleSheet(
                f"#ConfirmStatsBox {{ background-color: {PALETTE['bg_subtle']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 12px; }}"
            )
            sg = QGridLayout(stats_frame)
            sg.setContentsMargins(14, 12, 14, 12)
            sg.setHorizontalSpacing(14)
            sg.setVerticalSpacing(8)
            for idx, (k_txt, v_txt) in enumerate(stats_rows):
                cell = QVBoxLayout()
                cell.setSpacing(2)
                kl = QLabel(k_txt)
                kl.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11px; font-weight: 600;")
                vl = QLabel(v_txt)
                vl.setStyleSheet(f"color: {PALETTE['teal_dark']}; font-size: 13px; font-weight: 800;")
                cell.addWidget(kl)
                cell.addWidget(vl)
                sg.addLayout(cell, idx // 2, idx % 2)
            lay.addWidget(stats_frame)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_cancel = QPushButton(cancel_text)
        btn_cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_cancel.setMinimumHeight(42)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(lambda: self._finish(False))

        btn_ok = QPushButton(confirm_text)
        btn_ok.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_ok.setObjectName("DangerBtn" if danger else "PrimaryBtn")
        btn_ok.setIcon(
            get_vector_icon(
                "stop" if danger else "play",
                PALETTE["status_danger"] if danger else "#FFFFFF",
                15,
            )
        )
        btn_ok.setMinimumHeight(42)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(lambda: self._finish(True))

        btn_row.addWidget(btn_cancel, 1)
        btn_row.addWidget(btn_ok, 1)
        lay.addLayout(btn_row)
        outer.addLayout(lay)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.card)

    def _finish(self, accepted: bool) -> None:
        if self._overlay is not None:
            self._overlay.finish(accepted)
        elif accepted:
            self.accept()
        else:
            self.reject()

    def exec(self) -> int:  # type: ignore[override]
        parent = self.parentWidget()
        if parent is not None and parent.isVisible():
            self._overlay = CenteredModalOverlay(self.card, parent)
            ok = self._overlay.run_modal()
            return QDialog.DialogCode.Accepted if ok else QDialog.DialogCode.Rejected
        _center_on_parent_or_screen(self)
        return super().exec()


class ScreenshotPermissionDialog(QDialog):
    """Centered consent prompt shown on open when screenshot permission is not granted or restricted."""

    def __init__(self, reason: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pulse Tracker — Screenshot Permission")
        self.granted = False
        self._overlay: CenteredModalOverlay | None = None

        self.card = QFrame()
        self.card.setObjectName("AuthCard")
        self.card.setFixedWidth(480)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(14)

        logo = QLabel()
        logo.setPixmap(get_logo_pixmap(54))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(logo)

        title = QLabel("Screenshot Permission Required")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 18px; font-weight: 800;")
        lay.addWidget(title)

        sub = QLabel("Pulse Tracker captures encrypted work snapshots while you are Checked In.")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        sub.setObjectName("MutedLabel")
        lay.addWidget(sub)

        info_box = QFrame()
        info_box.setObjectName("Card")
        ib = QVBoxLayout(info_box)
        ib.setContentsMargins(16, 14, 16, 14)
        ib.setSpacing(8)

        points = [
            "Captured only while Checked In and Active (paused on Idle or Break).",
            "Encrypted locally with AES/Fernet at rest and synced securely to your Admin Control Panel.",
            "Audit screenshots are read-only and non-deletable once stored.",
            "If denied or restricted, Pulse Tracker will ask again on next open.",
        ]
        for pt in points:
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QLabel("●")
            dot.setFixedWidth(12)
            dot.setStyleSheet(f"color: {PALETTE['teal_primary']}; font-size: 10px;")
            dot.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            lbl = QLabel(pt)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 12.5px;")
            row.addWidget(dot)
            row.addWidget(lbl, 1)
            ib.addLayout(row)
        lay.addWidget(info_box)

        ok, os_msg = check_os_screenshot_permission()
        status_text = reason or os_msg
        self.os_status_lbl = QLabel(status_text)
        self.os_status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.os_status_lbl.setWordWrap(True)
        self.os_status_lbl.setStyleSheet(
            f"color: {PALETTE['teal_dark'] if ok else PALETTE['status_break']}; "
            "font-size: 12px; font-weight: 600;"
        )
        lay.addWidget(self.os_status_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_deny = QPushButton("Deny / Restrict")
        self.btn_deny.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_deny.setMinimumHeight(40)
        self.btn_deny.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_deny.clicked.connect(self._on_deny)

        self.btn_grant = QPushButton("Grant Screenshot Permission")
        self.btn_grant.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_grant.setObjectName("PrimaryBtn")
        self.btn_grant.setMinimumHeight(40)
        self.btn_grant.setIcon(get_vector_icon("shield", "#FFFFFF", 16))
        self.btn_grant.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_grant.clicked.connect(self._on_grant)

        btn_row.addWidget(self.btn_deny, 1)
        btn_row.addWidget(self.btn_grant, 2)
        lay.addLayout(btn_row)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.card)

    def exec(self) -> int:  # type: ignore[override]
        parent = self.parentWidget()
        if parent is not None and parent.isVisible():
            self._overlay = CenteredModalOverlay(self.card, parent)
            ok = self._overlay.run_modal()
            return QDialog.DialogCode.Accepted if ok else QDialog.DialogCode.Rejected
        _center_on_parent_or_screen(self)
        return super().exec()

    def _on_grant(self) -> None:
        allowed = request_os_screenshot_permission()
        if not allowed:
            _ok, msg = check_os_screenshot_permission()
            QMessageBox.warning(
                self,
                "OS Permission Restricted",
                f"{msg}\n\nPlease allow screen capture in your OS settings and try again.",
            )
            self.granted = False
            return
        self.granted = True
        if self._overlay is not None:
            self._overlay.finish(True)
        else:
            self.accept()

    def _on_deny(self) -> None:
        self.granted = False
        if self._overlay is not None:
            self._overlay.finish(False)
        else:
            self.reject()


class DailyWorkTicketDialog(QDialog):
    """Short, summarized manager-ready Daily Work Ticket displayed centered upon Check-Out."""

    def __init__(self, ticket: DailyWorkTicket, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ticket = ticket
        self.setWindowTitle(f"Daily Work Ticket — {ticket.ticket_id}")
        self._overlay: CenteredModalOverlay | None = None
        self._build_ui()

    def exec(self) -> int:  # type: ignore[override]
        parent = self.parentWidget()
        if parent is not None and parent.isVisible():
            self._overlay = CenteredModalOverlay(self.card, parent)
            ok = self._overlay.run_modal()
            return QDialog.DialogCode.Accepted if ok else QDialog.DialogCode.Rejected
        _center_on_parent_or_screen(self)
        return super().exec()

    def _close_modal(self) -> None:
        if self._overlay is not None:
            self._overlay.finish(True)
        else:
            self.accept()

    def _build_ui(self) -> None:
        self.card = QFrame()
        self.card.setObjectName("AuthCard")
        self.card.setFixedWidth(580)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Capture container (excludes action buttons so PNG/JPEG exports are clean)
        self.ticket_capture_area = QWidget()
        self.ticket_capture_area.setObjectName("TicketCaptureArea")
        self.ticket_capture_area.setStyleSheet(
            f"#TicketCaptureArea {{ background-color: {PALETTE['bg_surface']}; }}"
        )
        cap_lay = QVBoxLayout(self.ticket_capture_area)
        cap_lay.setContentsMargins(4, 4, 4, 4)
        cap_lay.setSpacing(12)

        # Compact Branded Ticket Header
        banner = QFrame()
        banner.setObjectName("TicketBanner")
        banner.setStyleSheet(
            f"#TicketBanner {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            f"stop:0 {PALETTE['teal_dark']}, stop:1 {PALETTE['teal_primary']}); "
            f"border-radius: 12px; }}"
        )
        bh = QHBoxLayout(banner)
        bh.setContentsMargins(16, 14, 16, 14)
        bh.setSpacing(12)

        logo = QLabel()
        logo.setStyleSheet("background: transparent;")
        logo.setPixmap(get_logo_pixmap(40))
        bh.addWidget(logo)

        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        t_lbl = QLabel(f"Daily Work Ticket  •  {self.ticket.ticket_id}")
        t_lbl.setStyleSheet(
            "color: #FFFFFF; font-size: 15px; font-weight: 800; background: transparent;"
        )
        sub_lbl = QLabel(
            f"{self.ticket.user_full_name} (@{self.ticket.username}) • {self.ticket.date_label}"
        )
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet(
            "color: #E7F8F2; font-size: 12px; font-weight: 600; background: transparent;"
        )
        h_col.addWidget(t_lbl)
        h_col.addWidget(sub_lbl)
        bh.addLayout(h_col, 1)

        pill = QLabel("CHECKED OUT")
        pill.setStyleSheet(
            "background-color: #D9FDD3; color: #008069; border-radius: 9px; "
            "padding: 4px 10px; font-weight: 800; font-size: 10.5px;"
        )
        bh.addWidget(pill)
        cap_lay.addWidget(banner)

        # Compact 3x3 Summary Grid
        summary_card = QFrame()
        summary_card.setObjectName("Card")
        grid = QGridLayout(summary_card)
        grid.setContentsMargins(12, 12, 12, 12)
        grid.setSpacing(8)

        items = [
            ("First Check-In", self.ticket.first_checkin_at.strftime("%I:%M:%S %p")),
            ("Last Check-Out", self.ticket.last_checkout_at.strftime("%I:%M:%S %p")),
            ("Shifts Today", str(self.ticket.shift_count)),
            ("Active Work", format_duration(self.ticket.total_active_seconds)),
            ("Idle Time", format_duration(self.ticket.total_idle_seconds)),
            ("Break Time", format_duration(self.ticket.total_break_seconds)),
            ("Day Span", format_duration(self.ticket.total_span_seconds)),
            ("Focus Score", f"{self.ticket.focus_score:.1f}%"),
            ("Screenshots", f"{self.ticket.screenshot_count} (AES Vault)"),
        ]
        for idx, (lbl_txt, val_txt) in enumerate(items):
            cell = QFrame()
            cell.setObjectName("TicketCell")
            cell.setMinimumHeight(52)
            cell.setStyleSheet(
                f"#TicketCell {{ background-color: {PALETTE['bg_subtle']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 8px; }}"
            )
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(10, 7, 10, 7)
            cl.setSpacing(2)
            l1 = QLabel(lbl_txt)
            l1.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 10.5px; font-weight: 600;")
            l2 = QLabel(val_txt)
            l2.setStyleSheet(f"color: {PALETTE['teal_dark']}; font-size: 12.5px; font-weight: 800;")
            cl.addWidget(l1)
            cl.addWidget(l2)
            grid.addWidget(cell, idx // 3, idx % 3)
        cap_lay.addWidget(summary_card)

        # Summarized Top Apps & Web Apps Card
        apps_card = QFrame()
        apps_card.setObjectName("Card")
        ac = QVBoxLayout(apps_card)
        ac.setContentsMargins(14, 12, 14, 12)
        ac.setSpacing(6)

        apps_hdr = QLabel("Top Apps (Ranked)")
        apps_hdr.setStyleSheet("font-weight: 700; font-size: 13px;")
        ac.addWidget(apps_hdr)

        if self.ticket.top_apps:
            for app in self.ticket.top_apps[:5]:
                row = QHBoxLayout()
                left = QLabel(f"#{app.rank}  <b>{html.escape(app.app_name)}</b> ({html.escape(app.category)})")
                left.setStyleSheet("font-size: 12px;")
                right = QLabel(
                    f"{format_duration(app.total_seconds, False)} ({app.percentage:.0f}%)"
                )
                right.setStyleSheet(f"color: {PALETTE['teal_dark']}; font-weight: 700; font-size: 12px;")
                row.addWidget(left, 1)
                row.addWidget(right)
                ac.addLayout(row)
        else:
            none_lbl = QLabel("No application usage recorded today.")
            none_lbl.setObjectName("MutedLabel")
            ac.addWidget(none_lbl)

        if self.ticket.web_apps:
            web_summary = "  •  ".join(
                f"#{w.rank} {w.web_app} ({format_duration(w.total_seconds, False)})"
                for w in self.ticket.web_apps[:5]
            )
            web_lbl = QLabel(f"<b>Web Apps:</b> {html.escape(web_summary)}")
            web_lbl.setWordWrap(True)
            web_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 11.5px; margin-top: 4px;")
            ac.addWidget(web_lbl)
        cap_lay.addWidget(apps_card)
        root.addWidget(self.ticket_capture_area)

        # Manager Actions
        actions = QHBoxLayout()
        actions.setSpacing(8)

        self.btn_copy = QPushButton("Copy Ticket")
        self.btn_copy.setObjectName("PrimaryBtn")
        self.btn_copy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self._copy_ticket)

        btn_png = QPushButton("PNG")
        btn_png.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_png.setIcon(get_vector_icon("download", PALETTE["teal_dark"], 15))
        btn_png.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_png.clicked.connect(lambda: self._save_image("png"))

        btn_jpg = QPushButton("JPEG")
        btn_jpg.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_jpg.setIcon(get_vector_icon("download", PALETTE["teal_dark"], 15))
        btn_jpg.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_jpg.clicked.connect(lambda: self._save_image("jpg"))

        btn_pdf = QPushButton("PDF")
        btn_pdf.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_pdf.setIcon(get_vector_icon("download", PALETTE["teal_dark"], 15))
        btn_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_pdf.clicked.connect(self._save_pdf)

        btn_txt = QPushButton(".txt")
        btn_txt.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_txt.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_txt.clicked.connect(self._save_txt)

        btn_close = QPushButton("Close")
        btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self._close_modal)

        actions.addWidget(self.btn_copy)
        actions.addWidget(btn_png)
        actions.addWidget(btn_jpg)
        actions.addWidget(btn_pdf)
        actions.addWidget(btn_txt)
        actions.addStretch(1)
        actions.addWidget(btn_close)
        root.addLayout(actions)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.card)

    def _copy_ticket(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(format_ticket_text(self.ticket))
        self.btn_copy.setText("Copied!")

    def _save_txt(self) -> None:
        default = Path.home() / f"{self.ticket.ticket_id}.txt"
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Save Work Ticket", str(default), "Text File (*.txt)"
        )
        if not chosen:
            return
        Path(chosen).write_text(format_ticket_text(self.ticket), encoding="utf-8")
        QMessageBox.information(self, "Ticket Saved", f"Saved work ticket to:\n{chosen}")

    def render_ticket_image(self, output_path: Path, fmt: str = "png") -> Path:
        """Render the ticket card to a crisp PNG or JPEG image file."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.ticket_capture_area.adjustSize()
        pixmap = self.ticket_capture_area.grab()
        qt_fmt = "JPEG" if fmt.lower() in ("jpg", "jpeg") else "PNG"
        quality = 95 if qt_fmt == "JPEG" else -1
        pixmap.save(str(output_path), qt_fmt, quality)
        return output_path

    def _save_image(self, fmt: str) -> None:
        ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else "png"
        label = "JPEG" if ext == "jpg" else "PNG"
        filter_str = "JPEG Image (*.jpg *.jpeg)" if ext == "jpg" else "PNG Image (*.png)"
        default = Path.home() / f"{self.ticket.ticket_id}.{ext}"
        chosen, _ = QFileDialog.getSaveFileName(
            self, f"Download Work Ticket ({label})", str(default), filter_str
        )
        if not chosen:
            return
        out = Path(chosen)
        if out.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            out = out.with_suffix(f".{ext}")
        self.render_ticket_image(out, ext)
        QMessageBox.information(self, f"{label} Saved", f"Downloaded Daily Work Ticket {label}:\n{out}")

    def _save_pdf(self) -> None:
        default = Path.home() / f"{self.ticket.ticket_id}.pdf"
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Download Work Ticket PDF", str(default), "PDF File (*.pdf)"
        )
        if not chosen:
            return
        out = Path(chosen)
        if out.suffix.lower() != ".pdf":
            out = out.with_suffix(".pdf")

        apps_rows = "".join(
            f"<tr><td>#{a.rank}</td><td>{html.escape(a.app_name)}</td><td>{html.escape(a.category)}</td>"
            f"<td>{format_duration(a.active_seconds)}</td><td>{format_duration(a.idle_seconds)}</td>"
            f"<td>{a.percentage:.1f}%</td></tr>"
            for a in self.ticket.top_apps[:10]
        ) or "<tr><td colspan='6'>No apps recorded.</td></tr>"

        web_rows = "".join(
            f"<tr><td>#{w.rank}</td><td>{html.escape(w.web_app)}</td><td>{html.escape(w.browser_name)}</td>"
            f"<td>{format_duration(w.active_seconds)}</td><td>{format_duration(w.idle_seconds)}</td></tr>"
            for w in self.ticket.web_apps[:10]
        ) or "<tr><td colspan='5'>No browser web apps recorded.</td></tr>"

        doc_html = f"""
        <html><body style="font-family: Arial, sans-serif; color: #111B21; font-size: 10pt;">
        <div style="background:#008069; color:#FFF; padding:12px 16px; border-radius:6px;">
          <h1 style="margin:0; font-size:14pt;">Pulse Tracker — Daily Work Ticket ({html.escape(self.ticket.ticket_id)})</h1>
          <p style="margin:4px 0 0 0; color:#E7F8F2;">
            {html.escape(self.ticket.user_full_name)} (@{html.escape(self.ticket.username)}) |
            {html.escape(self.ticket.user_role)} | {html.escape(self.ticket.date_label)}
          </p>
        </div>
        <table width="100%" border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse; margin-top:10px;">
          <tr>
            <td><b>First Check-In:</b> {self.ticket.first_checkin_at.strftime('%I:%M:%S %p')}</td>
            <td><b>Last Check-Out:</b> {self.ticket.last_checkout_at.strftime('%I:%M:%S %p')}</td>
            <td><b>Shifts Today:</b> {self.ticket.shift_count}</td>
          </tr>
          <tr>
            <td><b>Active Work:</b> {format_duration(self.ticket.total_active_seconds)}</td>
            <td><b>Idle Time:</b> {format_duration(self.ticket.total_idle_seconds)}</td>
            <td><b>Break Time:</b> {format_duration(self.ticket.total_break_seconds)}</td>
          </tr>
          <tr>
            <td><b>Total Span:</b> {format_duration(self.ticket.total_span_seconds)}</td>
            <td><b>Focus Score:</b> {self.ticket.focus_score:.1f}%</td>
            <td><b>Screenshots:</b> {self.ticket.screenshot_count}</td>
          </tr>
        </table>
        <h2 style="color:#008069;">Top Applications (Ranked)</h2>
        <table width="100%" border="1" cellspacing="0" cellpadding="5" style="border-collapse:collapse;">
          <tr style="background:#008069; color:#FFF;">
            <th>Rank</th><th>Application</th><th>Category</th><th>Active</th><th>Idle</th><th>Share</th>
          </tr>
          {apps_rows}
        </table>
        <h2 style="color:#008069;">Browser Web Apps &amp; Sites</h2>
        <table width="100%" border="1" cellspacing="0" cellpadding="5" style="border-collapse:collapse;">
          <tr style="background:#008069; color:#FFF;">
            <th>Rank</th><th>Web App</th><th>Browser</th><th>Active</th><th>Idle</th>
          </tr>
          {web_rows}
        </table>
        </body></html>
        """

        writer = QPdfWriter(str(out))
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageMargins(QMarginsF(14, 14, 14, 14), QPageLayout.Unit.Millimeter)
        doc = QTextDocument()
        doc.setHtml(doc_html)
        doc.print_(writer)
        QMessageBox.information(self, "PDF Saved", f"Downloaded Daily Work Ticket PDF:\n{out}")
