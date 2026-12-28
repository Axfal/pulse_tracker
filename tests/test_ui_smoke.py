"""Headless PySide6 UI smoke tests covering Auth -> Dashboard -> Check-In/Break/Out -> Exports."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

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

    # Should start on Auth view (Sign Up automatically selected when no local accounts exist)
    assert win.root_stack.currentIndex() == 0

    auth_v = win.auth_view
    auth_v.signup_name.setText("Nadia Tariq")
    auth_v.signup_username.setText("nadia_t")
    auth_v.signup_role.setText("Product Lead")
    auth_v.signup_password.setText("PulseTrack#2026")
    auth_v.signup_confirm.setText("PulseTrack#2026")
    with patch("pulse_tracker.ui.main_window.ScreenshotPermissionDialog.exec", return_value=0):
        auth_v.btn_signup.click()

        # Authenticated -> Workspace Dashboard
        assert win.root_stack.currentIndex() == 1
        assert "Nadia Tariq" in win.dashboard_view.greeting_lbl.text()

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

        # Cancel checkout -> session stays active
        with patch("pulse_tracker.ui.main_window.ConfirmModalDialog.exec", return_value=QDialog.DialogCode.Rejected):
            win.dashboard_view.btn_checkout.click()
            assert win.monitor.current_session is not None

        # Confirm checkout -> session ends and Daily Work Ticket opens
        with (
            patch("pulse_tracker.ui.main_window.ConfirmModalDialog.exec", return_value=QDialog.DialogCode.Accepted),
            patch("pulse_tracker.ui.main_window.DailyWorkTicketDialog.exec", return_value=0) as mock_ticket,
        ):
            win.dashboard_view.btn_checkout.click()
            assert win.monitor.current_session is None
            assert mock_ticket.called

        # Test PNG and JPEG ticket image export
        ticket = generate_daily_work_ticket(win.db, win._auth.user)
        t_dlg = DailyWorkTicketDialog(ticket)
        png_path = t_dlg.render_ticket_image(tmp_path / "ticket.png", "png")
        jpg_path = t_dlg.render_ticket_image(tmp_path / "ticket.jpg", "jpg")
        assert png_path.exists() and png_path.read_bytes().startswith(b"\x89PNG")
        assert jpg_path.exists() and jpg_path.read_bytes().startswith(b"\xff\xd8\xff")

    # Test Screenshot Permission state persistence
    with patch.object(QMessageBox, "information"):
        win.settings_view._set_screenshot_permission("granted")
    assert win._auth.user.settings["screenshot_permission_status"] == "granted"
    with patch("pulse_tracker.ui.main_window.ScreenshotPermissionDialog.exec") as mock_perm:
        win._ensure_screenshot_permission()
        assert not mock_perm.called  # Does NOT ask again once granted

    with patch.object(QMessageBox, "information"):
        win.settings_view._set_screenshot_permission("denied")
    assert win._auth.user.settings["screenshot_permission_status"] == "denied"
    with patch("pulse_tracker.ui.main_window.ScreenshotPermissionDialog.exec", return_value=0) as mock_perm2:
        win._ensure_screenshot_permission()
        assert mock_perm2.called  # Asks again when restricted/denied

    win._force_quit = True
    win.close()
