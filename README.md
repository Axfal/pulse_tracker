# Pulse Tracker

**Pulse Tracker** is a secure, local-first, cross-platform Python desktop activity and productivity tracker built with **PySide6**, **SQLite**, **bcrypt**, and **Fernet (AES) encryption**, styled in a clean **White & WhatsApp Green-Teal** interface with bundled **Google Fonts** (`Plus Jakarta Sans` & `JetBrains Mono`).

## Key Features

- **100% Local Authentication & Security**
  - Local Sign Up and Sign In by **Name or Username + Password**.
  - Passwords hashed with **bcrypt** (cost factor 12) + brute-force rate limiting.
  - Envelope-encrypted per-user vault key (**PBKDF2-HMAC-SHA256** + **Fernet**) so encrypted screenshots remain protected even across password changes.
  - Built-in **Lock Screen** and configurable idle **Auto-Lock**.
- **Shift Controls (Check In / Break / Check Out)**
  - Start tracking with **Check In**, pause with **Take Break / Resume Work**, and finalize shifts with **Check Out**.
  - Live active shift clock, active app/browser indicator, and system tray controls.
- **Activity Graphs (Daily, Weekly, Monthly, Yearly)**
  - Interactive stacked vector charts and focus-rate donut breakdown for **Daily** (24h), **Weekly** (7d), **Monthly** (30d), and **Yearly** (12m) views.
- **Most Used Apps & Browser Analytics**
  - Number-wise ranked applications (`#1`, `#2`, `#3`...) showing active time, idle time, category, and percentage share.
  - Dedicated **Browser Apps & Web Activity** tracking for Chrome, Firefox, Edge, Brave, Safari, Arc, Opera, Vivaldi, and Chromium, including active/idle time and page/tab titles.
- **Random Encrypted Screenshots**
  - Captures screenshots at randomized active intervals (configurable min/max minutes), encrypted locally at rest with a privacy mask toggle and full-resolution lightbox preview.
- **Tabular Reports & Downloads (Daily, Weekly, Monthly, Yearly)**
  - Inspect tracking tables inside the app and download formatted **Excel (`.xlsx`)**, **CSV (`.csv`)**, **PDF (`.pdf`)**, and **JSON (`.json`)** reports.
- **Cross-Platform (Windows, macOS, Linux)**
  - Native foreground window & idle detection adapters for Windows (`ctypes`/`win32`), macOS (`AppKit`/`Quartz`/`osascript`), Linux X11 (`python-xlib`/`libXss`), and Linux Wayland (`Mutter IdleMonitor`, `Hyprland`, `kdotool`, `gnome-screenshot`/`grim`).

## Project Structure

```text
src/pulse_tracker/
├── __main__.py              # Desktop entry point
├── config.py                # Paths, WhatsApp White & Teal palette, defaults
├── assets/
│   ├── fonts/               # Bundled Google Fonts (Plus Jakarta Sans, JetBrains Mono)
│   └── icons/               # Pulse Tracker SVG, PNG, and multi-res ICO logos
├── core/
│   ├── auth.py              # Local Sign Up / Sign In / Lock / Password rotation
│   ├── security.py          # bcrypt, PBKDF2 + Fernet vault encryption, rate limiter
│   ├── database.py          # Thread-safe SQLite WAL repository + heartbeat merging
│   ├── analytics.py         # Daily / Weekly / Monthly / Yearly aggregation engine
│   ├── exporter.py          # Excel (.xlsx), CSV, PDF, and JSON table exporters
│   └── models.py            # Domain dataclasses and enums
├── tracking/
│   ├── platform_tracker.py  # Windows / macOS / Linux window, browser & idle adapters
│   ├── screenshot.py        # Cross-platform capture & encrypted screenshot vault
│   └── monitor_service.py   # Shift state machine & random screenshot scheduler
└── ui/
    ├── brand.py             # Vector SVG logo & icon renderer
    ├── theme.py             # Google Fonts loader & White/Teal QSS theme
    ├── main_window.py       # Shell, sidebar navigation, lock dialog, system tray
    ├── widgets/             # Interactive QPainter charts & ranked KPI cards
    └── views/               # Auth, Dashboard, Apps/Browsers, Screenshots, Reports, Settings
packaging/
├── pulse_tracker.spec       # PyInstaller spec for .exe / .app / Linux binary
├── installer_windows.iss    # Inno Setup script for PulseTracker-Setup.exe
└── build.py                 # Cross-platform build helper
tests/                       # Automated unit, integration & headless UI test suite
```

## Running Locally

```bash
# Using the project virtual environment
.venv/bin/pulse-tracker
# or
PYTHONPATH=src .venv/bin/python -m pulse_tracker
```

## Running Tests

```bash
.venv/bin/pytest -v
```

## Building Standalone Executables (`.exe` / `.app` / Linux)

```bash
.venv/bin/python packaging/build.py
```

- **Windows**: Produces `dist/PulseTracker/PulseTracker.exe`. Compile `packaging/installer_windows.iss` with Inno Setup to create `dist/PulseTracker-Setup-1.0.0.exe`.
- **macOS**: Produces `dist/PulseTracker.app`.
- **Linux**: Produces `dist/PulseTracker/PulseTracker`.
