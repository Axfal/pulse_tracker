"""Headless PySide6 UI smoke tests covering Online Sign-In, Persistent Session, Check-In/Out, and PNG/JPEG Ticket."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QDialog

from pulse_tracker.core.analytics import generate_daily_work_ticket
from pulse_tracker.core.exporter import export_pdf
from pulse_tracker.core.models import SessionStatus, Timeframe
from pulse_tracker.ui.main_window import MainWindow
from pulse_tracker.ui.theme import build_stylesheet, load_google_fonts
from pulse_tracker.ui.views.dialogs import DailyWorkTicketDialog


def test_full_ui_workflow_offscreen(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    ui_fam, mono_fam = load_google_fonts(app)
    app.setStyleSheet(build_stylesheet(ui_fam, mono_fam))

    win = MainWindow(data_dir=tmp_path / "pulse_data", enable_tray=False)
    win.show()

    # Starts on Online Sign-In view (no local Sign Up)
    assert win.root_stack.currentIndex() == 0

    auth_v = win.auth_view
    auth_v.signin_identifier.setCurrentText("nadia_t")
    auth_v.signin_password.setText("PulseTrack#2026")
    auth_v.server_url_edit.setText("http://127.0.0.1:3000")

    mock_login = (
        200,
        {
            "token": "mock.jwt.token",
            "user": {
                "id": 7,
                "full_name": "Nadia Tariq",
                "username": "nadia_t",
                "role": "Product Lead",
            },
            "policy": {
                "poll_interval_seconds": 2,
                "idle_threshold_seconds": 120,
                "screenshots_enabled": True,
                "screenshot_min_minutes": 1,
                "screenshot_max_minutes": 10,
                "auto_lock_minutes": 15,
            },
        },
    )

    with (
        patch("pulse_tracker.core.auth._post_json", return_value=mock_login),
        patch("pulse_tracker.ui.main_window.ScreenshotPermissionDialog.exec", return_value=0),
        patch.object(win.sync_service, "trigger_sync"),
    ):
        auth_v.btn_signin.click()

        # Authenticated -> Workspace Dashboard (no manual snapshot buttons, no dotted sidebar focus)
        assert win.root_stack.currentIndex() == 1
        assert "Nadia Tariq" in win.dashboard_view.greeting_lbl.text()
        assert not hasattr(win.dashboard_view, "btn_snap")
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton
        for nav_btn in win._nav_buttons.values():
            assert nav_btn.focusPolicy() == Qt.FocusPolicy.NoFocus
        shot_btns = [b.text() for b in win.screenshots_view.findChildren(QPushButton)]
        assert "Capture Now" not in shot_btns
        assert "Snap Now" not in shot_btns

        # Check In -> Take Break -> Resume
        win.dashboard_view.btn_checkin.click()
        assert win.monitor.current_session is not None
        assert win.monitor.current_session.status == SessionStatus.CHECKED_IN

        win.dashboard_view.btn_break.click()
        assert win.monitor.current_session.status == SessionStatus.ON_BREAK

        win.dashboard_view.btn_break.click()
        assert win.monitor.current_session.status == SessionStatus.CHECKED_IN

        # Switch timeframes & views
        for tf in (Timeframe.DAILY, Timeframe.WEEKLY, Timeframe.MONTHLY, Timeframe.YEARLY):
            win.set_timeframe(tf)
            assert win._current_timeframe == tf

        for page in ("apps", "screenshots", "reports", "settings", "dashboard"):
            win.navigate_to(page)

        # Test PDF export via Qt QPdfWriter
        snap = win.dashboard_view._last_snapshot
        assert snap is not None and win._auth is not None
        pdf_path = export_pdf(snap, win._auth.user, tmp_path / "report.pdf")
        assert pdf_path.exists() and pdf_path.stat().st_size > 500

        # Verify Check-Out Alert Dialog UI renders shift summary cleanly
        from pulse_tracker.ui.views.dialogs import ConfirmModalDialog
        alert = ConfirmModalDialog(
            title="Confirm Check Out",
            message="End shift?",
            stats_rows=[
                ("Checked In At", "09:00:00 AM"),
                ("Active Work", "2h 15m"),
                ("Idle Time", "5m"),
                ("Break Time", "10m"),
            ],
        )
        assert "2h 15m" in "".join(lbl.text() for lbl in alert.findChildren(type(win.dashboard_view.greeting_lbl)))

        # Cancel checkout -> session stays active
        with patch("pulse_tracker.ui.main_window.ConfirmModalDialog.exec", return_value=QDialog.DialogCode.Rejected):
            win.dashboard_view.btn_checkout.click()
            assert win.monitor.current_session is not None

        # Confirm checkout -> session ends, telemetry queued, and Daily Work Ticket opens
        with (
            patch("pulse_tracker.ui.main_window.ConfirmModalDialog.exec", return_value=QDialog.DialogCode.Accepted),
            patch("pulse_tracker.ui.main_window.DailyWorkTicketDialog.exec", return_value=0) as mock_ticket,
        ):
            win.dashboard_view.btn_checkout.click()
            assert win.monitor.current_session is None
            assert mock_ticket.called
            assert win.db.count_pending_sync_items(win._auth.user.id) >= 1

        # Test PNG and JPEG ticket image export
        ticket = generate_daily_work_ticket(win.db, win._auth.user)
        t_dlg = DailyWorkTicketDialog(ticket)
        png_path = t_dlg.render_ticket_image(tmp_path / "ticket.png", "png")
        jpg_path = t_dlg.render_ticket_image(tmp_path / "ticket.jpg", "jpg")
        assert png_path.exists() and png_path.read_bytes().startswith(b"\x89PNG")
        assert jpg_path.exists() and jpg_path.read_bytes().startswith(b"\xff\xd8\xff")

    # Persistent session survives until explicit Sign Out
    assert win.auth_service.restore_persistent_session() is not None
    win.sign_out()
    assert win.auth_service.restore_persistent_session() is None

    win._force_quit = True
    win.close()
