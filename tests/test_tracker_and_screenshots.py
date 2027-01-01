"""Tests for browser/window normalization and encrypted screenshot vault."""

from __future__ import annotations

from datetime import datetime
import stat

from PIL import Image

from pulse_tracker.core.models import ScreenshotRecord
from pulse_tracker.core.security import generate_vault_key
from pulse_tracker.tracking.platform_tracker import build_window_info
from pulse_tracker.tracking.screenshot import ScreenshotVault


def test_browser_detection_and_categorization() -> None:
    chrome = build_window_info("google-chrome", "ActivityWatch Docs - Google Chrome")
    assert chrome.is_browser is True
    assert chrome.browser_name == "Google Chrome"
    assert chrome.page_title == "ActivityWatch Docs"
    assert chrome.category == "Development"

    linkedin = build_window_info("chrome.exe", "(2) Feed | LinkedIn - Google Chrome")
    assert linkedin.is_browser is True
    assert linkedin.browser_name == "Google Chrome"
    assert linkedin.web_app == "LinkedIn"
    assert linkedin.category == "Professional Networking"

    edge = build_window_info("msedge.exe", "Quarterly Sheet - Microsoft Edge")
    assert edge.is_browser is True
    assert edge.browser_name == "Microsoft Edge"
    assert edge.page_title == "Quarterly Sheet"

    vscode = build_window_info("code.exe", "app.py - Visual Studio Code")
    assert vscode.is_browser is False
    assert vscode.app_name == "Visual Studio Code"
    assert vscode.category == "Development"


def test_encrypted_screenshot_vault_roundtrip(vault: ScreenshotVault) -> None:
    key = generate_vault_key()
    img = Image.new("RGB", (640, 360), color=(0, 168, 132))
    now = datetime.now().astimezone()

    path, is_enc, w, h, size_bytes = vault.save_screenshot(
        user_id=1,
        image=img,
        captured_at=now,
        encrypt=True,
        vault_key=key,
    )
    assert is_enc is True
    assert path.exists()
    assert w == 640 and h == 360
    assert size_bytes > 0
    # Ensure ciphertext on disk is not raw JPEG header
    assert not path.read_bytes().startswith(b"\xff\xd8\xff")

    rec = ScreenshotRecord(
        id=1,
        user_id=1,
        session_id=1,
        captured_at=now,
        file_path=str(path),
        is_encrypted=True,
        app_name="Pulse Tracker",
        window_title="Dashboard",
        is_idle=False,
        width=w,
        height=h,
        file_size_bytes=size_bytes,
    )
    decrypted = vault.load_image_bytes(rec, key)
    assert decrypted is not None and decrypted.startswith(b"\xff\xd8\xff")

    # Audit screenshots are protected read-only (non-deletable)
    assert not bool(path.stat().st_mode & stat.S_IWRITE)

    # Identical timestamp must still produce a distinct file (Windows clock granularity safety)
    path2, *_ = vault.save_screenshot(
        user_id=1,
        image=img,
        captured_at=now,
        encrypt=True,
        vault_key=key,
    )
    assert path2.exists() and path2 != path


def test_continuous_random_screenshots_not_starved_by_policy_sync(db, vault) -> None:
    from datetime import timedelta
    from unittest.mock import MagicMock, patch
    from PySide6.QtWidgets import QApplication
    from pulse_tracker.core.auth import AuthSession
    from pulse_tracker.core.database import utc_now
    from pulse_tracker.core.security import generate_vault_key, hash_password
    from pulse_tracker.tracking.monitor_service import ActivityMonitorService
    from pulse_tracker.tracking.platform_tracker import build_window_info

    app = QApplication.instance() or QApplication([])
    _ = app

    key = generate_vault_key()
    salt = b"0123456789abcdef"
    user = db.create_user(
        full_name="Test Worker",
        username="worker1",
        password_hash=hash_password("Secret#123"),
        role="Member",
        encryption_salt=salt,
        wrapped_vault_key="wrapped",
        settings={
            "poll_interval_seconds": 2,
            "idle_threshold_seconds": 120,
            "screenshots_enabled": True,
            "screenshot_permission_status": "granted",
            "screenshot_min_minutes": 1,
            "screenshot_max_minutes": 10,
            "encrypt_screenshots": True,
            "auto_lock_minutes": 15,
        },
    )
    session = AuthSession(user=user, vault_key=key)

    tracker = MagicMock()
    tracker.get_idle_seconds.return_value = 0.0
    tracker.get_active_window.return_value = build_window_info("code", "main.py - Visual Studio Code")

    monitor = ActivityMonitorService(db, vault, tracker=tracker)
    captured = []
    monitor.screenshot_taken.connect(captured.append)

    monitor.attach_user(session)
    monitor.check_in()

    first_target = monitor.next_screenshot_at
    assert first_target is not None
    delta_sec = (first_target - utc_now()).total_seconds()
    assert 55 <= delta_sec <= 605
    assert monitor._screenshot_timer.isActive()

    # Repeated policy syncs with unchanged bounds must NOT reset the countdown
    monitor.refresh_settings()
    monitor.refresh_settings()
    assert monitor.next_screenshot_at == first_target

    img = Image.new("RGB", (320, 200), color=(0, 168, 132))
    with patch("pulse_tracker.tracking.monitor_service.capture_screen_image", return_value=img):
        # Simulate timer/poll firing at scheduled time -> Shot 1
        monitor._next_screenshot_at = utc_now() - timedelta(seconds=1)
        monitor._on_screenshot_timer()
        assert len(captured) == 1
        second_target = monitor.next_screenshot_at
        assert second_target is not None
        assert second_target > utc_now() + timedelta(seconds=50)

        # Simulate second continuous capture -> Shot 2
        monitor._next_screenshot_at = utc_now() - timedelta(seconds=1)
        monitor._on_poll_tick(force_dt=2.0)
        assert len(captured) == 2

        # Verify 3 more consecutive random intervals stay strictly in [1m, 10m] and keep firing
        for expected_count in (3, 4, 5):
            monitor._next_screenshot_at = utc_now() - timedelta(seconds=1)
            monitor._on_screenshot_timer()
            assert len(captured) == expected_count
            nxt = monitor.next_screenshot_at
            assert nxt is not None
            nxt_delta = (nxt - utc_now()).total_seconds()
            assert 55 <= nxt_delta <= 605

        # Idle pauses capture without losing due shot; resuming activity captures immediately
        tracker.get_idle_seconds.return_value = 300.0
        monitor._next_screenshot_at = utc_now() - timedelta(seconds=1)
        monitor._on_poll_tick(force_dt=2.0)
        assert len(captured) == 5
        assert monitor.next_screenshot_at is not None

        tracker.get_idle_seconds.return_value = 0.0
        monitor._on_poll_tick(force_dt=2.0)
        assert len(captured) == 6

    # Break pauses scheduling; resume restarts it
    monitor.toggle_break()
    assert monitor.next_screenshot_at is None
    assert not monitor._screenshot_timer.isActive()

    monitor.toggle_break()
    assert monitor.next_screenshot_at is not None
    assert monitor._screenshot_timer.isActive()

    # Transient capture failure schedules short 20s retry backoff
    with patch("pulse_tracker.tracking.monitor_service.capture_screen_image", return_value=None):
        monitor._next_screenshot_at = utc_now() - timedelta(seconds=1)
        monitor._on_screenshot_timer()
        assert len(captured) == 6
        assert monitor.next_screenshot_at is not None
        retry_delta = (monitor.next_screenshot_at - utc_now()).total_seconds()
        assert 15 <= retry_delta <= 25

    monitor.check_out()
    assert monitor.next_screenshot_at is None
    assert not monitor._screenshot_timer.isActive()
    monitor.detach_user()
