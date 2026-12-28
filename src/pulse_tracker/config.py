"""Application configuration, OS-standard paths, and WhatsApp-inspired White & Teal theme tokens."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from platformdirs import user_data_dir, user_config_dir

APP_NAME = "Pulse Tracker"
APP_SLUG = "PulseTracker"
APP_VERSION = "1.0.0"
DEFAULT_BACKEND_URL = os.environ.get(
    "PULSE_TRACKER_API_URL", "https://pulse-tracker-admin.vercel.app"
).rstrip("/")


def get_bundle_dir() -> Path:
    """Return the package root directory, supporting both source and PyInstaller frozen bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "pulse_tracker"
    return Path(__file__).resolve().parent


def get_assets_dir() -> Path:
    """Return the path to bundled assets (fonts, icons)."""
    bundle = get_bundle_dir()
    assets = bundle / "assets"
    if assets.exists():
        return assets
    return Path(__file__).resolve().parent / "assets"


def get_data_dir(override: Path | None = None) -> Path:
    """Return the OS-appropriate local data directory with secure permissions."""
    base = Path(override) if override else Path(
        os.environ.get("PULSE_TRACKER_DATA_DIR") or user_data_dir(APP_SLUG, appauthor=False)
    )
    base.mkdir(parents=True, exist_ok=True)
    _secure_mkdir(base)
    return base


def get_config_dir(override: Path | None = None) -> Path:
    """Return the OS-appropriate local config directory."""
    base = Path(override) if override else Path(
        os.environ.get("PULSE_TRACKER_CONFIG_DIR") or user_config_dir(APP_SLUG, appauthor=False)
    )
    base.mkdir(parents=True, exist_ok=True)
    _secure_mkdir(base)
    return base


def _secure_mkdir(path: Path) -> None:
    """Restrict directory permissions to the current user on POSIX systems."""
    if os.name == "posix":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def secure_file_permissions(path: Path) -> None:
    """Restrict file permissions to owner read/write on POSIX systems."""
    if os.name == "posix" and path.exists():
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def protect_immutable_file(path: Path) -> None:
    """Mark stored audit screenshot files read-only so they cannot be accidentally modified/deleted."""
    if not path.exists():
        return
    if os.name == "posix":
        try:
            os.chmod(path, 0o400)
        except OSError:
            pass
    elif os.name == "nt":
        try:
            import ctypes

            FILE_ATTRIBUTE_READONLY = 0x01
            ctypes.windll.kernel32.SetFileAttributesW(str(path), FILE_ATTRIBUTE_READONLY)
        except Exception:
            pass


# WhatsApp-inspired White & Green-Teal Design System
PALETTE = {
    # Brand & Accents
    "teal_dark": "#008069",       # Primary brand header / deep teal
    "teal_primary": "#00A884",    # Primary CTA buttons & active highlights
    "teal_hover": "#008F72",      # Hover state for primary buttons
    "teal_pressed": "#00755D",    # Pressed state
    "whatsapp_green": "#25D366",  # Vibrant pulse dot / active indicator
    "mint_soft": "#E7F8F2",       # Soft teal pill background
    "mint_bubble": "#D9FDD3",     # WhatsApp outgoing bubble tint for badges

    # Surfaces
    "bg_canvas": "#F0F2F5",       # WhatsApp Web warm-cool light canvas
    "bg_surface": "#FFFFFF",      # Elevated pure white cards
    "bg_subtle": "#F7F8FA",       # Secondary panel / table header surface
    "bg_sidebar": "#FFFFFF",      # Clean white sidebar with crisp border
    "border": "#E2E8EE",          # Subtle crisp border
    "border_strong": "#CBD5E1",   # Focused/hover border

    # Typography
    "text_primary": "#111B21",    # Deep charcoal-ink (WhatsApp Web primary text)
    "text_secondary": "#54656F",  # Secondary descriptive text
    "text_muted": "#667781",      # Muted labels & timestamps

    # Status Semantics
    "status_active": "#00A884",
    "status_active_bg": "#E7F8F2",
    "status_break": "#D97706",
    "status_break_bg": "#FEF3C7",
    "status_idle": "#64748B",
    "status_idle_bg": "#F1F5F9",
    "status_danger": "#DC2626",
    "status_danger_bg": "#FEE2E2",

    # Chart & Category Palette (harmonious with Teal & White)
    "chart_active": "#00A884",
    "chart_idle": "#94A3B8",
    "chart_break": "#F59E0B",
    "chart_grid": "#EDF1F5",
    "cat_dev": "#008069",
    "cat_browser": "#0EA5E9",
    "cat_comm": "#25D366",
    "cat_docs": "#6366F1",
    "cat_media": "#EC4899",
    "cat_other": "#64748B",
}

DEFAULT_SETTINGS = {
    "poll_interval_seconds": 2,
    "idle_threshold_seconds": 120,
    "screenshots_enabled": True,
    "screenshot_permission_status": "not_asked",  # "not_asked" | "granted" | "denied"
    "screenshot_min_minutes": 1,
    "screenshot_max_minutes": 10,
    "encrypt_screenshots": True,
    "auto_lock_minutes": 15,
    "minimize_to_tray": True,
    "excluded_apps": [],
}
