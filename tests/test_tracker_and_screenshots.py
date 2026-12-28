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
