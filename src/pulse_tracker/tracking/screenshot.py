"""Cross-platform random screenshot engine with optional Fernet encryption at rest."""

from __future__ import annotations

import io
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageStat

from pulse_tracker.config import protect_immutable_file, secure_file_permissions
from pulse_tracker.core.models import ScreenshotRecord
from pulse_tracker.core.security import decrypt_bytes, encrypt_bytes
from pulse_tracker.tracking.platform_tracker import _clean_subprocess_env

logger = logging.getLogger(__name__)


def check_os_screenshot_permission() -> tuple[bool, str]:
    """Check whether OS-level screen recording / screenshot permission is available."""
    if sys.platform == "darwin":
        try:
            import ctypes

            cg = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
            )
            cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
            allowed = bool(cg.CGPreflightScreenCaptureAccess())
            if not allowed:
                return (
                    False,
                    "macOS Screen Recording permission is restricted. Enable Pulse Tracker in "
                    "System Settings → Privacy & Security → Screen Recording.",
                )
        except Exception:
            pass
        return True, "macOS screen capture permission active."

    if sys.platform.startswith("linux"):
        has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
        if not has_display:
            return True, "Offscreen display mode."
        has_tool = any(
            shutil.which(cmd) for cmd in ("gnome-screenshot", "grim", "spectacle", "scrot")
        )
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" and not has_tool:
            return (
                False,
                "No Wayland screenshot backend found (gnome-screenshot, grim, or spectacle).",
            )
        return True, "Linux screen capture available."

    return True, "Windows screen capture available."


def request_os_screenshot_permission() -> bool:
    """Trigger OS-level screen capture consent prompt when supported (macOS)."""
    if sys.platform == "darwin":
        try:
            import ctypes

            cg = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
            )
            cg.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
            return bool(cg.CGRequestScreenCaptureAccess())
        except Exception:
            return False
    allowed, _msg = check_os_screenshot_permission()
    return allowed

MAX_WIDTH = 1920
JPEG_QUALITY = 82


def _encode_image_bytes(img: Image.Image) -> tuple[bytes, int, int]:
    """Resize if oversized and encode as optimized RGB JPEG bytes."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    if w > MAX_WIDTH:
        ratio = MAX_WIDTH / float(w)
        new_size = (MAX_WIDTH, max(1, int(h * ratio)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
        w, h = img.size
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return buf.getvalue(), w, h


def _is_blank_image(img: Image.Image) -> bool:
    """Detect all-black captures (common when mss runs under restricted Wayland)."""
    try:
        small = img.resize((64, 64)).convert("L")
        stat = ImageStat.Stat(small)
        return stat.stddev[0] < 1.0 and stat.mean[0] < 2.0
    except Exception:
        return False


def capture_screen_image() -> Image.Image | None:
    """Capture the primary screen across Windows, macOS, X11, and Wayland."""
    # 1. Try mss first (fast & works on Windows, macOS, Linux X11; monitors[0] = complete screen)
    try:
        import mss

        with mss.mss() as sct:
            monitor = sct.monitors[0]
            raw = sct.grab(monitor)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            if not _is_blank_image(img):
                return img
    except Exception as exc:
        logger.debug("mss capture failed: %s", exc)

    # 2. Linux Wayland / CLI fallbacks
    if sys.platform.startswith("linux"):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            for cmd in (
                ["gnome-screenshot", "-f", tmp_path],
                ["grim", tmp_path],
                ["spectacle", "-b", "-n", "-o", tmp_path],
                ["scrot", tmp_path],
            ):
                if shutil.which(cmd[0]):
                    res = subprocess.run(
                        cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=4,
                        env=_clean_subprocess_env(),
                    )
                    if res.returncode == 0 and Path(tmp_path).exists() and Path(tmp_path).stat().st_size > 0:
                        with Image.open(tmp_path) as loaded:
                            return loaded.copy()
        except Exception:
            pass
        finally:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass

    # 3. Qt QScreen fallback (always works inside active Qt session)
    try:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            pixmap = screen.grabWindow(0)
            if not pixmap.isNull():
                qbuf = QBuffer()
                qbuf.open(QIODevice.OpenModeFlag.WriteOnly)
                pixmap.save(qbuf, "PNG")
                data = bytes(qbuf.data())
                qbuf.close()
                if data:
                    with Image.open(io.BytesIO(data)) as loaded:
                        if not _is_blank_image(loaded):
                            return loaded.copy()
    except Exception:
        pass

    # 4. All screen capture backends unavailable or returned blank
    logger.warning("capture_screen_image: all capture backends failed or returned blank")
    return None


class ScreenshotVault:
    """Saves, encrypts, decrypts, and deletes local user screenshots."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(self.base_dir, 0o700)
            except OSError:
                pass

    def user_dir(self, user_id: int) -> Path:
        udir = self.base_dir / f"user_{user_id}"
        udir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(udir, 0o700)
            except OSError:
                pass
        return udir

    def save_screenshot(
        self,
        user_id: int,
        image: Image.Image,
        captured_at: datetime,
        encrypt: bool,
        vault_key: bytes | None,
    ) -> tuple[Path, bool, int, int, int]:
        """Persist image to local vault, returning (path, is_encrypted, width, height, byte_size)."""
        raw_bytes, width, height = _encode_image_bytes(image)
        use_enc = bool(encrypt and vault_key)
        stamp = captured_at.strftime("%Y%m%d_%H%M%S_%f")
        ext = "ptenc" if use_enc else "jpg"
        out_path = self.user_dir(user_id) / f"shot_{stamp}_{uuid.uuid4().hex[:8]}.{ext}"
        while out_path.exists():
            out_path = self.user_dir(user_id) / f"shot_{stamp}_{uuid.uuid4().hex[:8]}.{ext}"

        payload = encrypt_bytes(raw_bytes, vault_key) if (use_enc and vault_key) else raw_bytes
        out_path.write_bytes(payload)
        secure_file_permissions(out_path)
        protect_immutable_file(out_path)
        return out_path, use_enc, width, height, len(payload)

    @staticmethod
    def load_image_bytes(record: ScreenshotRecord, vault_key: bytes | None) -> bytes | None:
        """Read and decrypt (if encrypted) screenshot JPEG bytes in memory."""
        path = Path(record.file_path)
        if not path.exists():
            return None
        raw = path.read_bytes()
        if record.is_encrypted:
            if not vault_key:
                return None
            return decrypt_bytes(raw, vault_key)
        return raw

    @staticmethod
    def delete_file(file_path: str) -> None:
        try:
            Path(file_path).unlink(missing_ok=True)
        except OSError:
            pass
