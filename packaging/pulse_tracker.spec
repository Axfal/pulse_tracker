# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for Pulse Tracker (Windows .exe, macOS .app, Linux binary)."""

from __future__ import annotations

import platform
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ASSETS = SRC / "pulse_tracker" / "assets"

if platform.system() == "Windows":
    icon_file = str(ASSETS / "icons" / "logo.ico")
else:
    icon_file = str(ASSETS / "icons" / "logo.png")

hidden_imports = [
    "bcrypt",
    "cryptography",
    "cryptography.fernet",
    "openpyxl",
    "mss",
    "PIL",
    "psutil",
    "platformdirs",
    "pydantic",
]

if platform.system() == "Linux":
    hidden_imports += [
        "Xlib.display",
        "Xlib.X",
        "Xlib.ext.xinerama",
        "Xlib.support.unix_connect",
    ]
elif platform.system() == "Windows":
    hidden_imports += ["win32api", "win32gui", "win32process"]
elif platform.system() == "Darwin":
    hidden_imports += ["AppKit", "Quartz"]

datas = [
    (str(ASSETS / "fonts"), "pulse_tracker/assets/fonts"),
    (str(ASSETS / "icons"), "pulse_tracker/assets/icons"),
]

a = Analysis(
    [str(SRC / "pulse_tracker" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PulseTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="PulseTracker",
)

if platform.system() == "Darwin":
    app = BUNDLE(
        coll,
        name="PulseTracker.app",
        icon=icon_file,
        bundle_identifier="app.pulsetracker.desktop",
        info_plist={
            "CFBundleShortVersionString": "1.0.0",
            "CFBundleVersion": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSUIElement": False,
            "NSScreenCaptureUsageDescription": (
                "Pulse Tracker captures periodic work screenshots while you are "
                "Checked In and Active, according to your organization's policy."
            ),
        },
    )
