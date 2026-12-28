"""Cross-platform active window, browser tab, and idle time detection (Windows, macOS, Linux)."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass

import psutil


def _clean_subprocess_env() -> dict[str, str]:
    """Return an environment without PyInstaller's LD_LIBRARY_PATH so host tools run cleanly."""
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        orig = env.get("LD_LIBRARY_PATH_ORIG")
        if orig is not None:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env

# Normalized friendly application names
FRIENDLY_APP_NAMES = {
    "code": "Visual Studio Code",
    "code.exe": "Visual Studio Code",
    "cursor": "Cursor",
    "pycharm": "PyCharm",
    "pycharm64.exe": "PyCharm",
    "google-chrome": "Google Chrome",
    "chrome": "Google Chrome",
    "chrome.exe": "Google Chrome",
    "chromium": "Chromium",
    "chromium-browser": "Chromium",
    "firefox": "Mozilla Firefox",
    "firefox.exe": "Mozilla Firefox",
    "msedge": "Microsoft Edge",
    "msedge.exe": "Microsoft Edge",
    "brave": "Brave Browser",
    "brave-browser": "Brave Browser",
    "brave.exe": "Brave Browser",
    "safari": "Safari",
    "opera": "Opera",
    "vivaldi": "Vivaldi",
    "arc": "Arc Browser",
    "slack": "Slack",
    "slack.exe": "Slack",
    "discord": "Discord",
    "discord.exe": "Discord",
    "teams": "Microsoft Teams",
    "ms-teams.exe": "Microsoft Teams",
    "zoom": "Zoom",
    "zoom.exe": "Zoom",
    "whatsapp": "WhatsApp",
    "telegram-desktop": "Telegram",
    "telegram.exe": "Telegram",
    "spotify": "Spotify",
    "spotify.exe": "Spotify",
    "vlc": "VLC Media Player",
    "explorer.exe": "File Explorer",
    "finder": "Finder",
    "nautilus": "Files",
    "org.gnome.nautilus": "Files",
    "gnome-terminal-server": "Terminal",
    "ptyxis": "Terminal",
    "alacritty": "Alacritty",
    "kitty": "Kitty",
    "wezterm-gui": "WezTerm",
    "iterm2": "iTerm2",
    "windowsterminal.exe": "Windows Terminal",
    "cmd.exe": "Command Prompt",
    "powershell.exe": "PowerShell",
    "pulse-tracker": "Pulse Tracker",
    "pulsetracker": "Pulse Tracker",
}

BROWSER_DEFINITIONS = [
    ("google chrome", "Google Chrome"),
    ("chrome", "Google Chrome"),
    ("chromium", "Chromium"),
    ("microsoft edge", "Microsoft Edge"),
    ("msedge", "Microsoft Edge"),
    ("mozilla firefox", "Mozilla Firefox"),
    ("firefox", "Mozilla Firefox"),
    ("brave", "Brave Browser"),
    ("safari", "Safari"),
    ("opera", "Opera"),
    ("vivaldi", "Vivaldi"),
    ("arc", "Arc Browser"),
    ("zen browser", "Zen Browser"),
]

BROWSER_SUFFIX_RE = re.compile(
    r"\s*[-—|]\s*(Google Chrome|Chromium|Mozilla Firefox|Firefox|Microsoft Edge|"
    r"Brave|Brave Browser|Safari|Opera|Vivaldi|Arc|Zen Browser)(?:\s*\(.*\))?$",
    re.IGNORECASE,
)


KNOWN_WEB_APPS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\blinkedin\b", re.IGNORECASE), "LinkedIn", "Professional Networking"),
    (re.compile(r"\bgithub\b", re.IGNORECASE), "GitHub", "Development"),
    (re.compile(r"\bgitlab\b", re.IGNORECASE), "GitLab", "Development"),
    (re.compile(r"\bbitbucket\b", re.IGNORECASE), "Bitbucket", "Development"),
    (re.compile(r"\bstack\s*overflow\b", re.IGNORECASE), "Stack Overflow", "Development"),
    (re.compile(r"\bchatgpt\b", re.IGNORECASE), "ChatGPT", "AI & Research"),
    (re.compile(r"\bclaude\b", re.IGNORECASE), "Claude", "AI & Research"),
    (re.compile(r"\bgemini\b", re.IGNORECASE), "Google Gemini", "AI & Research"),
    (re.compile(r"\bgmail\b", re.IGNORECASE), "Gmail", "Communication"),
    (re.compile(r"\boutlook\b", re.IGNORECASE), "Outlook Web", "Communication"),
    (re.compile(r"\bwhatsapp\b", re.IGNORECASE), "WhatsApp Web", "Communication"),
    (re.compile(r"\bslack\b", re.IGNORECASE), "Slack Web", "Communication"),
    (re.compile(r"\bgoogle\s+meet\b|\bmeet\.google\b", re.IGNORECASE), "Google Meet", "Communication"),
    (re.compile(r"\bmicrosoft\s+teams\b", re.IGNORECASE), "Microsoft Teams Web", "Communication"),
    (re.compile(r"\bzoom\b", re.IGNORECASE), "Zoom Web", "Communication"),
    (re.compile(r"\bdiscord\b", re.IGNORECASE), "Discord Web", "Communication"),
    (re.compile(r"\bgoogle\s+docs\b", re.IGNORECASE), "Google Docs", "Productivity & Docs"),
    (re.compile(r"\bgoogle\s+sheets\b", re.IGNORECASE), "Google Sheets", "Productivity & Docs"),
    (re.compile(r"\bgoogle\s+slides\b", re.IGNORECASE), "Google Slides", "Productivity & Docs"),
    (re.compile(r"\bgoogle\s+drive\b", re.IGNORECASE), "Google Drive", "Productivity & Docs"),
    (re.compile(r"\bgoogle\s+calendar\b", re.IGNORECASE), "Google Calendar", "Productivity & Docs"),
    (re.compile(r"\bnotion\b", re.IGNORECASE), "Notion", "Productivity & Docs"),
    (re.compile(r"\bfigma\b", re.IGNORECASE), "Figma", "Design"),
    (re.compile(r"\bcanva\b", re.IGNORECASE), "Canva", "Design"),
    (re.compile(r"\bjira\b|\batlassian\b", re.IGNORECASE), "Jira / Atlassian", "Project Management"),
    (re.compile(r"\blinear\b", re.IGNORECASE), "Linear", "Project Management"),
    (re.compile(r"\btrello\b", re.IGNORECASE), "Trello", "Project Management"),
    (re.compile(r"\basana\b", re.IGNORECASE), "Asana", "Project Management"),
    (re.compile(r"\byoutube\b", re.IGNORECASE), "YouTube", "Media & Entertainment"),
    (re.compile(r"\bnetflix\b", re.IGNORECASE), "Netflix", "Media & Entertainment"),
    (re.compile(r"\bspotify\b", re.IGNORECASE), "Spotify Web", "Media & Entertainment"),
    (re.compile(r"\breddit\b", re.IGNORECASE), "Reddit", "Social & Media"),
    (re.compile(r"\bfacebook\b", re.IGNORECASE), "Facebook", "Social & Media"),
    (re.compile(r"\binstagram\b", re.IGNORECASE), "Instagram", "Social & Media"),
    (re.compile(r"\bx\s*/\s*twitter\b|\btwitter\b|\bon\s+x\b", re.IGNORECASE), "X (Twitter)", "Social & Media"),
    (re.compile(r"\baws\b|\bamazon web services\b", re.IGNORECASE), "AWS Console", "Development"),
    (re.compile(r"\blocalhost\b|127\.0\.0\.1", re.IGNORECASE), "Localhost Dev", "Development"),
    (re.compile(r"\bgoogle\s+search\b|\b-\s*google\s*$", re.IGNORECASE), "Google Search", "Browsers"),
]


@dataclass(slots=True)
class ActiveWindowInfo:
    """Normalized active window metadata."""

    app_name: str
    window_title: str
    category: str
    is_browser: bool
    browser_name: str
    page_title: str
    web_app: str = ""


def normalize_app_name(raw_name: str) -> str:
    """Convert raw process/WM_CLASS string to a clean human-readable app name."""
    cleaned = (raw_name or "").strip()
    if not cleaned:
        return "Desktop"
    lower = cleaned.lower()
    if lower in FRIENDLY_APP_NAMES:
        return FRIENDLY_APP_NAMES[lower]
    if lower.endswith(".exe"):
        stem = cleaned[:-4]
        return FRIENDLY_APP_NAMES.get(stem.lower(), stem.replace("-", " ").title())
    if "." in cleaned and cleaned.count(".") >= 2 and lower.startswith(("org.", "com.", "io.")):
        tail = cleaned.rsplit(".", 1)[-1]
        return tail.replace("-", " ").title()
    return cleaned.replace("-", " ").title() if cleaned.islower() else cleaned


def detect_browser_info(app_name: str, window_title: str) -> tuple[bool, str, str]:
    """Identify whether the active window is a browser and extract the page/tab title."""
    app_l = (app_name or "").lower()
    title = (window_title or "").strip()
    title_l = title.lower()

    detected_browser = ""
    for token, canonical in BROWSER_DEFINITIONS:
        if token in app_l:
            detected_browser = canonical
            break

    if not detected_browser:
        for token, canonical in BROWSER_DEFINITIONS:
            if title_l.endswith(f"- {token}") or title_l.endswith(f"— {token}"):
                detected_browser = canonical
                break

    if not detected_browser:
        return False, "", ""

    page_title = BROWSER_SUFFIX_RE.sub("", title).strip()
    if not page_title or page_title.lower() == detected_browser.lower():
        page_title = "New Tab"
    return True, detected_browser, page_title


def detect_web_app(page_title: str) -> tuple[str, str]:
    """Identify a known web application/site and category from a browser tab title."""
    clean = (page_title or "").strip()
    if not clean or clean.lower() in ("new tab", "untitled", "start page"):
        return "New Tab", "Browsers"

    for pattern, canonical, cat in KNOWN_WEB_APPS:
        if pattern.search(clean):
            return canonical, cat

    # Extract trailing segment after common web title separators ('|', '—', '-', '·')
    parts = [p.strip() for p in re.split(r"\s+[|\-—·]\s+", clean) if p.strip()]
    if len(parts) >= 2:
        candidate = parts[-1]
        if 2 <= len(candidate) <= 32:
            return candidate, "Browsers"

    # Strip notification counters like '(3) Site Name'
    no_count = re.sub(r"^\(\d+\)\s*", "", clean).strip()
    return (no_count[:36] if no_count else "Web Page"), "Browsers"


def categorize_app(app_name: str, window_title: str, is_browser: bool, web_app: str = "") -> str:
    """Assign an activity category using industry-standard productivity rules."""
    if is_browser:
        _w_name, w_cat = detect_web_app(window_title)
        if w_cat != "Browsers":
            return w_cat
        t = window_title.lower()
        if any(k in t for k in ("docs", "python", "qt", "api", "developer")):
            return "Development"
        return "Browsers"

    combined = f"{app_name} {window_title}".lower()
    if any(
        k in combined
        for k in (
            "code", "pycharm", "cursor", "intellij", "terminal", "iterm",
            "alacritty", "kitty", "wezterm", "powershell", "cmd", "git",
            "docker", "postman", "xcode", "vim", "neovim", "antigravity",
        )
    ):
        return "Development"
    if any(
        k in combined
        for k in ("whatsapp", "slack", "discord", "teams", "zoom", "telegram", "signal", "thunderbird", "mail")
    ):
        return "Communication"
    if any(
        k in combined
        for k in ("word", "excel", "powerpoint", "libreoffice", "notion", "obsidian", "figma", "notes", "pdf")
    ):
        return "Productivity & Docs"
    if any(k in combined for k in ("spotify", "vlc", "mpv", "steam", "music", "video")):
        return "Media & Entertainment"
    if any(k in combined for k in ("pulse tracker", "explorer", "finder", "files", "settings", "desktop")):
        return "System & Utilities"
    return "Other"


def build_window_info(raw_app: str, window_title: str) -> ActiveWindowInfo:
    """Construct normalized ActiveWindowInfo from raw OS app and title strings."""
    app_name = normalize_app_name(raw_app)
    clean_title = (window_title or app_name).strip()
    is_browser, browser_name, page_title = detect_browser_info(app_name, clean_title)
    web_app = ""
    if is_browser and browser_name:
        app_name = browser_name
        web_app, web_cat = detect_web_app(page_title)
        category = web_cat if web_cat != "Browsers" else categorize_app(app_name, clean_title, True, web_app)
    else:
        category = categorize_app(app_name, clean_title, False)
    return ActiveWindowInfo(
        app_name=app_name,
        window_title=clean_title,
        category=category,
        is_browser=is_browser,
        browser_name=browser_name,
        page_title=page_title,
        web_app=web_app,
    )


class PlatformTracker:
    """Cross-platform OS adapter for active window inspection and user idle time."""

    def __init__(self) -> None:
        self.platform = sys.platform
        self._x11_display = None
        self._x11_failed = False

    def get_idle_seconds(self) -> float:
        """Return system-wide user idle duration in seconds."""
        if self.platform == "win32":
            return self._idle_windows()
        if self.platform == "darwin":
            return self._idle_macos()
        return self._idle_linux()

    def get_active_window(self, own_window_title: str = "") -> ActiveWindowInfo:
        """Return the currently focused desktop window and application."""
        raw_app, title = "", ""
        if self.platform == "win32":
            raw_app, title = self._window_windows()
        elif self.platform == "darwin":
            raw_app, title = self._window_macos()
        else:
            raw_app, title = self._window_linux()

        if not raw_app and own_window_title:
            return build_window_info("Pulse Tracker", own_window_title)
        if not raw_app:
            raw_app = "Desktop"
        return build_window_info(raw_app, title or raw_app)

    # ------------------------------------------------------------------
    # Windows
    # ------------------------------------------------------------------
    @staticmethod
    def _idle_windows() -> float:
        try:
            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

            lii = LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
                return max(0.0, millis / 1000.0)
        except Exception:
            pass
        return 0.0

    @staticmethod
    def _window_windows() -> tuple[str, str]:
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return "", ""
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value

            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            app_name = ""
            if pid.value:
                try:
                    app_name = psutil.Process(pid.value).name()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            return app_name, title
        except Exception:
            return "", ""

    # ------------------------------------------------------------------
    # macOS
    # ------------------------------------------------------------------
    @staticmethod
    def _idle_macos() -> float:
        try:
            import Quartz  # type: ignore

            return float(
                Quartz.CGEventSourceSecondsSinceLastEventType(
                    Quartz.kCGEventSourceStateCombinedSessionState,
                    Quartz.kCGAnyInputEventType,
                )
            )
        except Exception:
            pass
        try:
            out = subprocess.check_output(
                ["ioreg", "-c", "IOHIDSystem"], text=True, timeout=1.5
            )
            m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
            if m:
                return int(m.group(1)) / 1_000_000_000.0
        except Exception:
            pass
        return 0.0

    @staticmethod
    def _window_macos() -> tuple[str, str]:
        try:
            from AppKit import NSWorkspace  # type: ignore
            import Quartz  # type: ignore

            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            app_name = front.localizedName() if front else ""
            pid = front.processIdentifier() if front else 0
            title = ""
            if pid:
                windows = Quartz.CGWindowListCopyWindowInfo(
                    Quartz.kCGWindowListOptionOnScreenOnly
                    | Quartz.kCGWindowListExcludeDesktopElements,
                    Quartz.kCGNullWindowID,
                )
                for win in windows or []:
                    if win.get("kCGWindowOwnerPID") == pid and win.get("kCGWindowLayer", 0) == 0:
                        title = win.get("kCGWindowName", "") or ""
                        if title:
                            break
            return str(app_name or ""), str(title or "")
        except Exception:
            pass

        try:
            script = (
                'tell application "System Events"\n'
                'set frontApp to first application process whose frontmost is true\n'
                'set appName to name of frontApp\n'
                'set winTitle to ""\n'
                'try\n'
                'set winTitle to name of front window of frontApp\n'
                'end try\n'
                'return appName & "|||" & winTitle\n'
                'end tell'
            )
            out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=1.5).strip()
            if "|||" in out:
                app, title = out.split("|||", 1)
                return app.strip(), title.strip()
        except Exception:
            pass
        return "", ""

    # ------------------------------------------------------------------
    # Linux (X11 + Wayland)
    # ------------------------------------------------------------------
    @staticmethod
    def _idle_linux() -> float:
        clean_env = _clean_subprocess_env()
        # 1. GNOME Mutter IdleMonitor via D-Bus (Wayland & GNOME X11)
        if shutil.which("gdbus"):
            try:
                out = subprocess.check_output(
                    [
                        "gdbus",
                        "call",
                        "--session",
                        "--dest",
                        "org.gnome.Mutter.IdleMonitor",
                        "--object-path",
                        "/org/gnome/Mutter/IdleMonitor/Core",
                        "--method",
                        "org.gnome.Mutter.IdleMonitor.GetIdletime",
                    ],
                    text=True,
                    timeout=1.2,
                    stderr=subprocess.DEVNULL,
                    env=clean_env,
                )
                m = re.search(r"(\d+)", out)
                if m:
                    return int(m.group(1)) / 1000.0
            except Exception:
                pass

        # 2. xprintidle on X11
        if shutil.which("xprintidle"):
            try:
                out = subprocess.check_output(
                    ["xprintidle"], text=True, timeout=1.0, env=clean_env
                ).strip()
                return int(out) / 1000.0
            except Exception:
                pass

        # 3. libXss via ctypes
        try:
            class XScreenSaverInfo(ctypes.Structure):
                _fields_ = [
                    ("window", ctypes.c_ulong),
                    ("state", ctypes.c_int),
                    ("til_or_since", ctypes.c_ulong),
                    ("idle", ctypes.c_ulong),
                    ("event_mask", ctypes.c_ulong),
                ]

            xlib = ctypes.cdll.LoadLibrary("libX11.so.6")
            xss = ctypes.cdll.LoadLibrary("libXss.so.1")
            xlib.XOpenDisplay.restype = ctypes.c_void_p
            dpy = xlib.XOpenDisplay(None)
            if dpy:
                try:
                    root = xlib.XDefaultRootWindow(ctypes.c_void_p(dpy))
                    xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(XScreenSaverInfo)
                    info = xss.XScreenSaverAllocInfo()
                    if info:
                        xss.XScreenSaverQueryInfo(ctypes.c_void_p(dpy), root, info)
                        idle_ms = info.contents.idle
                        xlib.XFree(info)
                        return idle_ms / 1000.0
                finally:
                    xlib.XCloseDisplay(ctypes.c_void_p(dpy))
        except Exception:
            pass

        return 0.0

    def _window_linux(self) -> tuple[str, str]:
        # 1. Sway / Hyprland / KDE Wayland CLI tools if available
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
            try:
                import json

                data = json.loads(
                    subprocess.check_output(["hyprctl", "activewindow", "-j"], text=True, timeout=1.0)
                )
                if data.get("class") or data.get("title"):
                    return str(data.get("class", "")), str(data.get("title", ""))
            except Exception:
                pass

        if shutil.which("kdotool"):
            try:
                wid = subprocess.check_output(["kdotool", "getactivewindow"], text=True, timeout=1.0).strip()
                if wid:
                    title = subprocess.check_output(["kdotool", "getwindowname", wid], text=True, timeout=1.0).strip()
                    cls = subprocess.check_output(["kdotool", "getwindowclassname", wid], text=True, timeout=1.0).strip()
                    if cls or title:
                        return cls, title
            except Exception:
                pass

        # 2. X11 / XWayland _NET_ACTIVE_WINDOW via python-xlib
        app, title = self._window_x11()
        if app or title:
            return app, title

        # 3. Wayland heuristic fallback when compositor blocks cross-app window reading
        return self._linux_foreground_fallback()

    def _window_x11(self) -> tuple[str, str]:
        if self._x11_failed or not os.environ.get("DISPLAY"):
            return "", ""
        try:
            from Xlib import X, display as xdisplay  # type: ignore

            if self._x11_display is None:
                self._x11_display = xdisplay.Display()
            dpy = self._x11_display
            root = dpy.screen().root
            net_active = dpy.intern_atom("_NET_ACTIVE_WINDOW")
            prop = root.get_full_property(net_active, X.AnyPropertyType)
            if not prop or not prop.value:
                return "", ""
            win_id = prop.value[0]
            if not win_id:
                return "", ""

            win = dpy.create_resource_object("window", win_id)
            title = ""
            net_name = dpy.intern_atom("_NET_WM_NAME")
            utf8_prop = win.get_full_property(net_name, 0)
            if utf8_prop and utf8_prop.value:
                raw_val = utf8_prop.value
                title = raw_val.decode("utf-8", errors="replace") if isinstance(raw_val, bytes) else str(raw_val)
            if not title:
                title = str(win.get_wm_name() or "")

            app_name = ""
            wm_class = win.get_wm_class()
            if wm_class:
                app_name = str(wm_class[-1] or wm_class[0])

            if not app_name:
                pid_atom = dpy.intern_atom("_NET_WM_PID")
                pid_prop = win.get_full_property(pid_atom, X.AnyPropertyType)
                if pid_prop and pid_prop.value:
                    try:
                        app_name = psutil.Process(int(pid_prop.value[0])).name()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass

            return app_name, title
        except Exception:
            self._x11_failed = True
            return "", ""

    @staticmethod
    def _linux_foreground_fallback() -> tuple[str, str]:
        """Identify active user desktop process when Wayland isolates window titles."""
        candidates: list[tuple[float, str]] = []
        known_gui = (
            "code", "cursor", "pycharm", "chrome", "google-chrome", "firefox",
            "brave", "msedge", "slack", "discord", "zoom", "spotify", "nautilus", "ptyxis",
        )
        try:
            uid = os.getuid() if hasattr(os, "getuid") else None
            for proc in psutil.process_iter(["name", "uids", "cpu_percent"]):
                info = proc.info
                if uid is not None and info.get("uids") and info["uids"].real != uid:
                    continue
                pname = (info.get("name") or "").lower()
                if any(g in pname for g in known_gui):
                    candidates.append((float(info.get("cpu_percent") or 0.0), str(info.get("name") or "")))
        except Exception:
            pass
        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1], ""
        return "", ""
